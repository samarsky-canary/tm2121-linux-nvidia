using System;
using System.Diagnostics;
using System.Threading;
using System.Security.Cryptography;
using System.Runtime.InteropServices;
using System.Text;
public static class W0Bench {
    static long count;
    static volatile bool stop;
    static Thread[] workers;
    public static void StartCpu(){
        stop=false;
        count=0;
        workers=new Thread[Environment.ProcessorCount];
        for(int i=0;i<workers.Length;i++){
            workers[i]=new Thread(()=>{
                var data=new byte[1<<20];
                RandomNumberGenerator.Fill(data);
                byte[] hash=new byte[32];
                while(!stop){
                    SHA256.HashData(data,hash);
                    data[0]=hash[0];
                    Interlocked.Increment(ref count);
                }
            }){IsBackground=true};
            workers[i].Start();
        }
    }
    public static long Blocks()=>Interlocked.Read(ref count);
    public static void StopCpu(){stop=true;foreach(var t in workers)t.Join();}
    const string lib="nvcuda.dll";
    [DllImport(lib)] static extern int cuInit(uint flags);
    [DllImport(lib)] static extern int cuDeviceGetByPCIBusId(out int d,string pci);
    [DllImport(lib)] static extern int cuCtxCreate_v2(out IntPtr ctx,uint flags,int device);
    [DllImport(lib)] static extern int cuCtxDestroy_v2(IntPtr ctx);
    [DllImport(lib)] static extern int cuModuleLoadData(out IntPtr module,byte[] image);
    [DllImport(lib)] static extern int cuModuleGetFunction(out IntPtr f,IntPtr module,string name);
    [DllImport(lib)] static extern int cuMemAlloc_v2(out ulong ptr,ulong bytes);
    [DllImport(lib)] static extern int cuMemcpyDtoH_v2(float[] host,ulong src,ulong bytes);
    [DllImport(lib)] static extern int cuLaunchKernel(IntPtr f,uint gx,uint gy,uint gz,uint bx,uint by,uint bz,uint sm,IntPtr stream,IntPtr[] args,IntPtr extra);
    [DllImport(lib)] static extern int cuCtxSynchronize();
    static void Check(int status){if(status!=0)throw new Exception("CUDA "+status);}
    static IntPtr ctx,fn,arg;
    static ulong output;
    const int threads=262144, loops=1024, chains=8, unroll=4;
    public const double GflopPerKernel=2.0*threads*loops*chains*unroll/1e9;
    public static void StartGpu(){
        Check(cuInit(0));
        Check(cuDeviceGetByPCIBusId(out int device,"0000:01:00.0"));
        Check(cuCtxCreate_v2(out ctx,4,device)); // blocking sync keeps host load low
        string ptx=@".version 7.0
.target sm_80
.address_size 64
.visible .entry calc(.param .u64 dst) {
.reg .u64 p,q;
.reg .u32 i,t,b;
.reg .pred more;
.reg .f32 x<8>;
mov.u32 b,%ctaid.x;
mov.u32 t,%tid.x;
mad.lo.u32 t,b,256,t;
ld.param.u64 p,[dst];
mul.wide.u32 q,t,4;
add.u64 p,p,q;
mov.u32 i,1024;
cvt.rn.f32.u32 x0,t;
";
        for(int k=1;k<chains;k++)ptx+=$"add.f32 x{k},x0,{k}.0;\n";
        ptx+="again:\n";
        for(int j=0;j<unroll;j++)for(int k=0;k<chains;k++)
            ptx+=$"fma.rn.f32 x{k},x{k},0f3f7fffff,0f3e800000;\n";
        ptx+="sub.u32 i,i,1; setp.ne.u32 more,i,0; @more bra again;\n";
        for(int k=1;k<chains;k++)ptx+=$"add.f32 x0,x0,x{k};\n";
        ptx+="st.global.f32 [p],x0; ret; }\n\0";
        Check(cuModuleLoadData(out IntPtr mod,Encoding.ASCII.GetBytes(ptx)));
        Check(cuModuleGetFunction(out fn,mod,"calc"));
        Check(cuMemAlloc_v2(out output,threads*4));
        arg=Marshal.AllocHGlobal(8);
        Marshal.WriteInt64(arg,(long)output);
        Batch();
        float[] sample=new float[1];
        Check(cuMemcpyDtoH_v2(sample,output,4));
        if(!(sample[0]>8210 && sample[0]<8230))throw new Exception("CUDA result "+sample[0]);
    }
    public static void Batch(){
        for(int n=0;n<4;n++)Check(cuLaunchKernel(fn,threads/256,1,1,256,1,1,0,IntPtr.Zero,new[]{arg},IntPtr.Zero));
        Check(cuCtxSynchronize());
    }
    public static void StopGpu(){
        if(arg!=IntPtr.Zero)Marshal.FreeHGlobal(arg);
        if(ctx!=IntPtr.Zero)Check(cuCtxDestroy_v2(ctx));
        ctx=arg=IntPtr.Zero;
    }
}
