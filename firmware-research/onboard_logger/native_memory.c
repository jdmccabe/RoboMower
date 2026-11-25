/* Freestanding byte operations. No newlib state or system calls are linked. */
#include <stddef.h>
void *memcpy(void *out,const void *in,size_t size)
{
    unsigned char *d=out; const unsigned char *s=in;
    for(size_t i=0;i<size;++i)d[i]=s[i];
    return out;
}
void *memset(void *out,int value,size_t size)
{
    unsigned char *d=out;
    for(size_t i=0;i<size;++i)d[i]=(unsigned char)value;
    return out;
}
void *memmove(void *out,const void *in,size_t size)
{
    unsigned char *d=out; const unsigned char *s=in;
    if(d<s)for(size_t i=0;i<size;++i)d[i]=s[i];
    else for(size_t i=size;i>0;--i)d[i-1]=s[i-1];
    return out;
}
int memcmp(const void *a,const void *b,size_t size)
{
    const unsigned char *x=a,*y=b;
    for(size_t i=0;i<size;++i)if(x[i]!=y[i])return (int)x[i]-(int)y[i];
    return 0;
}
size_t strlen(const char *text) { size_t size=0; while(text[size])++size; return size; }
int strcmp(const char *a,const char *b)
{
    while(*a && *a==*b){++a;++b;} return (int)(unsigned char)*a-(int)(unsigned char)*b;
}
int strncmp(const char *a,const char *b,size_t size)
{
    for(size_t i=0;i<size;++i)if(a[i]!=b[i]||!a[i])return (int)(unsigned char)a[i]-(int)(unsigned char)b[i];
    return 0;
}
