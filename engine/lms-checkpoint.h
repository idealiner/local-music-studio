#pragma once
// Local Music Studio checkpoint extension. MIT. CPU turbo, single item only.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#ifdef max
#undef max
#endif
#ifdef min
#undef min
#endif
#include <io.h>
#define fsync _commit
#define fileno _fileno
#define access _access
#ifndef F_OK
#define F_OK 0
#endif
static int lms_publish(const char * from,const char * to) {
    for(int attempt=0;attempt<100;++attempt) {
        if(MoveFileExA(from,to,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))return 0;
        DWORD error=GetLastError();
        if(error!=ERROR_SHARING_VIOLATION && error!=ERROR_ACCESS_DENIED)return -1;
        Sleep(20);
    }
    return -1;
}
#else
#include <unistd.h>
#include <fcntl.h>
static int lms_publish(const char * from,const char * to) {return rename(from,to);}
#endif
static std::string lms_dir() { const char * p=getenv("LMS_CHECKPOINT_DIR"); return p?p:""; }
static uint64_t lms_hash(const float * p, size_t n) {
    uint64_t h=1469598103934665603ULL;
    const unsigned char * b=reinterpret_cast<const unsigned char *>(p);
    for(size_t i=0;i<n*sizeof(float);++i) {h^=b[i];h*=1099511628211ULL;} return h;
}
static void lms_write(const std::string & name, const std::vector<float> & values) {
    if(lms_dir().empty())return;
    std::string dest=lms_dir()+"/"+name, tmp=dest+".tmp";
    FILE * f=fopen(tmp.c_str(),"wb"); if(!f)throw std::runtime_error("Cannot save checkpoint");
    uint64_t hdr[3]={0x4c4d534350303031ULL,values.size(),lms_hash(values.data(),values.size())};
    bool ok=fwrite(hdr,sizeof(hdr),1,f)==1 && fwrite(values.data(),sizeof(float),values.size(),f)==values.size();
    ok=fflush(f)==0 && ok; ok=fsync(fileno(f))==0 && ok; ok=fclose(f)==0 && ok;
    if(!ok || lms_publish(tmp.c_str(),dest.c_str()))throw std::runtime_error("Checkpoint write failed");
#ifndef _WIN32
    int fd=::open(lms_dir().c_str(),O_RDONLY|O_DIRECTORY); if(fd>=0){fsync(fd);close(fd);}
#endif
}
static bool lms_read(const std::string & name, std::vector<float> & values, size_t expected=0) {
    if(lms_dir().empty())return false;
    FILE * f=fopen((lms_dir()+"/"+name).c_str(),"rb"); if(!f)return false;
    uint64_t h[3]={};
    bool ok=fread(h,sizeof(h),1,f)==1 && h[0]==0x4c4d534350303031ULL && h[1]>0 && h[1]<100000000ULL && (!expected || h[1]==expected);
    if(ok){ values.resize(h[1]); ok=fread(values.data(),sizeof(float),values.size(),f)==values.size() && fgetc(f)==EOF && lms_hash(values.data(),values.size())==h[2]; }
    fclose(f); if(!ok)throw std::runtime_error("Damaged or incompatible checkpoint; original saved steps retained");
    return true;
}
