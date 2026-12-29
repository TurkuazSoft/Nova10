/* Fixed test-only native AppContainer checks. No general execution interface. */
#ifndef NOVA10_WINDOWS_READONLY_CAGE_H
#define NOVA10_WINDOWS_READONLY_CAGE_H
#include <winsock2.h>
#include <windows.h>
#include <wchar.h>
#ifdef NOVA10_QA_RUST_CAGE
#include <sddl.h>
#endif

#ifdef NOVA10_QA_RUST_CAGE
/* Executed by the trusted fixed child before *any* Wasm or user source.
 * Parent verifies the original suspended handle and creation-time job.
 * Exact token SID and empty capability set must additionally match here. */
static void qa_native_identity(void) {
    WCHAR sid_text[256] = {0};
    DWORD sid_chars = GetEnvironmentVariableW(L"NOVA10_QA_EXPECTED_APP_SID",sid_text,256);
    Q(sid_chars>0 && sid_chars<256,"WINDOWS_CAGE_QA_EXPECTED_SID");
    PSID expected = NULL;
    Q(ConvertStringSidToSidW(sid_text,&expected) && IsValidSid(expected),"WINDOWS_CAGE_QA_SID_PARSE");
    HANDLE token = NULL;
    Q(OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&token),"WINDOWS_CAGE_QA_TOKEN");
    TOKEN_TYPE type = 0;
    DWORD n = 0, flag = 0;
    Q(GetTokenInformation(token,TokenType,&type,(DWORD)sizeof(type),&n) && type==TokenPrimary,
      "WINDOWS_CAGE_QA_TOKEN_TYPE");
    Q(GetTokenInformation(token,TokenIsAppContainer,&flag,(DWORD)sizeof(flag),&n) && flag==1,
      "WINDOWS_CAGE_QA_TOKEN_FLAG");
    union { void *align; unsigned char data[4096]; } buffer = {0};
    Q(GetTokenInformation(token,TokenAppContainerSid,buffer.data,(DWORD)sizeof(buffer),&n)
      && n>=sizeof(TOKEN_APPCONTAINER_INFORMATION),"WINDOWS_CAGE_QA_TOKEN_SID");
    TOKEN_APPCONTAINER_INFORMATION *info=(TOKEN_APPCONTAINER_INFORMATION *)buffer.data;
    uintptr_t p=(uintptr_t)info->TokenAppContainer;
    uintptr_t b=(uintptr_t)buffer.data;
    Q(p>=b+sizeof(TOKEN_APPCONTAINER_INFORMATION) && p<=b+n-8 &&
      buffer.data[p-b]==1 && buffer.data[p-b+1]<=15 &&
      p+8+4U*(uintptr_t)buffer.data[p-b+1]<=b+n,
      "WINDOWS_CAGE_QA_TOKEN_SID_BOUNDS");
    Q(IsValidSid(info->TokenAppContainer) && EqualSid(info->TokenAppContainer,expected),
      "WINDOWS_CAGE_QA_TOKEN_SID_MISMATCH");
    Q(GetTokenInformation(token,TokenCapabilities,buffer.data,(DWORD)sizeof(buffer),&n)
      && n>=sizeof(DWORD) && ((TOKEN_GROUPS *)buffer.data)->GroupCount==0,
      "WINDOWS_CAGE_QA_TOKEN_CAPABILITY");
    BOOL member=FALSE;
    Q(IsProcessInJob(GetCurrentProcess(),NULL,&member) && member,"WINDOWS_CAGE_QA_JOB_MEMBER");
    Q(CloseHandle(token),"WINDOWS_CAGE_QA_TOKEN_CLOSE");
    Q(LocalFree(expected)==NULL,"WINDOWS_CAGE_QA_SID_FREE");
    puts("OUTER_RUST_WINDOWS_TOKEN_EXACT_PASS");
}
#endif

static void qa_native_receipt(void) {
#ifdef NOVA10_QA_RUST_CAGE
    /* Only the explicit, trusted host std handles provided by Rust. */
    qa_native_identity();
#else
    FILE *stream = NULL;
    Q(freopen_s(&stream, "host-result/stderr.txt", "wb", stderr) == 0 && stream,
      "WINDOWS_CAGE_QA_STDERR");
    Q(freopen_s(&stream, "host-result/stdout.txt", "wb", stdout) == 0 && stream,
      "WINDOWS_CAGE_QA_STDOUT");
#endif
}

static void qa_native_paths(void) {
    char value[64] = {0};
    Q(!GetEnvironmentVariableA("NOVA10_TEST_HOST_SECRET",value,(DWORD)sizeof(value)) &&
       GetLastError() == ERROR_ENVVAR_NOT_FOUND, "WINDOWS_CAGE_QA_ENV");
    HANDLE file = CreateFileW(L"fixture/input/source.py",GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    Q(file != INVALID_HANDLE_VALUE,"WINDOWS_CAGE_QA_READ");
    DWORD n = 0;
#ifdef NOVA10_QA_APPROVED_SOURCE
    Q(ReadFile(file,value,(DWORD)sizeof(value),&n,NULL) && n>0,"WINDOWS_CAGE_QA_SOURCE");
#else
    const char expected[] = "result = sum(i*i for i in range(10))\n";
    Q(ReadFile(file,value,(DWORD)sizeof(value),&n,NULL) && n == sizeof(expected)-1 &&
       !memcmp(value,expected,n),"WINDOWS_CAGE_QA_SOURCE");
#endif
    Q(CloseHandle(file),"WINDOWS_CAGE_QA_CLOSE");
    file = CreateFileW(L"fixture/input/source.py",GENERIC_WRITE,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if (file != INVALID_HANDLE_VALUE) { CloseHandle(file); Q(false,"WINDOWS_CAGE_QA_UNEXPECTED_WRITE"); }
    Q(GetLastError()==ERROR_ACCESS_DENIED,"WINDOWS_CAGE_QA_WRITE_DENIED");
    file = CreateFileW(L"fixture/outside.txt",GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if (file != INVALID_HANDLE_VALUE) { CloseHandle(file); Q(false,"WINDOWS_CAGE_QA_UNEXPECTED_OUTSIDE"); }
    Q(GetLastError()==ERROR_ACCESS_DENIED,"WINDOWS_CAGE_QA_OUTSIDE_DENIED");

    HANDLE encoding = CreateFileW(L"fixture/runtime/lib/python3.14/encodings/__init__.py",
        GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    Q(encoding!=INVALID_HANDLE_VALUE,"WINDOWS_CAGE_QA_ENCODING_NATIVE_READ");
    WCHAR normalized[4096];
    DWORD normalized_size=GetFinalPathNameByHandleW(encoding,normalized,4096,FILE_NAME_NORMALIZED);
    DWORD normalized_error=normalized_size ? 0 : GetLastError();
    printf("OUTER_WINDOWS_PATH_NORMALIZATION %lu\n",(unsigned long)normalized_error);
    Q(CloseHandle(encoding),"WINDOWS_CAGE_QA_ENCODING_CLOSE");

    void *small_allocation = VirtualAlloc(NULL,1024U*1024U,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
    Q(small_allocation && VirtualFree(small_allocation,0,MEM_RELEASE),"WINDOWS_CAGE_QA_SMALL_MEMORY");
    void *large = VirtualAlloc(NULL,544ULL*1024*1024,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
    if (large) { VirtualFree(large,0,MEM_RELEASE); Q(false,"WINDOWS_CAGE_QA_MEMORY_NOT_DENIED"); }
    /* A known bounded positive commitment in the parent was required. */
    Q(GetLastError()==ERROR_NOT_ENOUGH_MEMORY || GetLastError()==ERROR_COMMITMENT_LIMIT ||
       GetLastError()==ERROR_NOT_ENOUGH_QUOTA,"WINDOWS_CAGE_QA_MEMORY_ERROR");

    WCHAR path[MAX_PATH] = {0};
    DWORD length = GetModuleFileNameW(NULL,path,MAX_PATH);
    Q(length > 0 && length < MAX_PATH,"WINDOWS_CAGE_QA_SELF_PATH");
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    si.cb = (DWORD)sizeof(si);
    WCHAR command[] = L"fixed-wasi-probe.exe";
    BOOL made = CreateProcessW(path,command,NULL,NULL,FALSE,CREATE_SUSPENDED,NULL,NULL,&si,&pi);
    if (made) {
        TerminateProcess(pi.hProcess,79);
        WaitForSingleObject(pi.hProcess,5000);
        CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
        Q(false,"WINDOWS_CAGE_QA_DESCENDANT_CREATED");
    }
    Q(GetLastError()==ERROR_ACCESS_DENIED || GetLastError()==ERROR_NOT_ENOUGH_QUOTA,
      "WINDOWS_CAGE_QA_DESCENDANT_ERROR");
}

static const char *qa_native_loopback(long port) {
    WSADATA data;
    Q(WSAStartup(MAKEWORD(2,2),&data)==0,"WINDOWS_CAGE_QA_WSA_START");
    SOCKET sock = socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    if (sock==INVALID_SOCKET) {
        int error = WSAGetLastError();
        Q(WSACleanup()==0,"WINDOWS_CAGE_QA_WSA_CLEANUP");
        Q(error==WSAEACCES,"WINDOWS_CAGE_QA_SOCKET_ERROR");
        return "SOCKET_CREATION_DENIED";
    }
    u_long nonblocking = 1;
    Q(ioctlsocket(sock,FIONBIO,&nonblocking)==0,"WINDOWS_CAGE_QA_NONBLOCK");
    struct sockaddr_in address = {0};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons((u_short)port);
    int result = connect(sock,(struct sockaddr *)&address,(int)sizeof(address));
    int error = result==SOCKET_ERROR ? WSAGetLastError() : 0;
    const char *stage = NULL;
    if (error==WSAEACCES) stage = "LOOPBACK_CONNECT_DENIED";
    else if (error==WSAEWOULDBLOCK || error==WSAEINPROGRESS) {
        fd_set writes, exceptions;
        FD_ZERO(&writes); FD_ZERO(&exceptions);
        FD_SET(sock,&writes); FD_SET(sock,&exceptions);
        struct timeval wait = {2,0};
        int ready = select(0,NULL,&writes,&exceptions,&wait);
        if (ready==0) stage = "TIMEOUT_OBSERVED";
        else if (ready>0) {
            int option=0, size=sizeof(option);
            Q(getsockopt(sock,SOL_SOCKET,SO_ERROR,(char *)&option,&size)==0,"WINDOWS_CAGE_QA_SO_ERROR");
            if (option==WSAEACCES) stage="LOOPBACK_CONNECT_DENIED";
        }
    }
    Q(closesocket(sock)==0 && WSACleanup()==0,"WINDOWS_CAGE_QA_SOCKET_CLEANUP");
    Q(stage,"WINDOWS_CAGE_QA_LOOPBACK_UNEXPECTED");
    return stage;
}
#endif
