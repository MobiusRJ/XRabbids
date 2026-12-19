#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

#define PATH_CAP (32768u)

static int join_path(wchar_t *out, size_t cap, const wchar_t *dir, const wchar_t *name)
{
    return swprintf(out, cap, L"%ls\\%ls", dir, name) >= 0;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)command_line; (void)show;
    wchar_t folder[PATH_CAP], python[PATH_CAP], script[PATH_CAP], command[PATH_CAP * 2];
    DWORD n = GetModuleFileNameW(NULL, folder, PATH_CAP);
    if (!n || n >= PATH_CAP) return 2;
    while (n && folder[n - 1] != L'\\') --n;
    if (!n) return 2;
    folder[n - 1] = 0;
    if (!join_path(python, PATH_CAP, folder, L"runtime\\python\\pythonw.exe") ||
        !join_path(script, PATH_CAP, folder, L"run_game.py")) return 2;
    if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"A instalação do XRabbids está incompleta. Execute o setup para reparar os arquivos.",
                    L"XRabbids", MB_OK | MB_ICONERROR);
        return 2;
    }
    if (swprintf(command, PATH_CAP * 2, L"\"%ls\" \"%ls\"", python, script) < 0) return 2;
    STARTUPINFOW startup = { sizeof startup };
    PROCESS_INFORMATION process;
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0, NULL, folder, &startup, &process)) {
        wchar_t text[256];
        swprintf(text, 256, L"Não foi possível iniciar o runtime do XRabbids (%lu).", GetLastError());
        MessageBoxW(NULL, text, L"XRabbids", MB_OK | MB_ICONERROR);
        return 1;
    }
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    return (int)code;
}
