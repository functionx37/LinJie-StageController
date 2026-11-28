/* Runs in the Office UI thread before ShowWindow/SetWindowPos can expose the
 * owned, uniquely named cache presentation. No Python executes in Office. */
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>

typedef struct {
    DWORD thread;
    WCHAR token[128];
    int left, top, width, height;
    LONG intercepted;
    LONG callbacks, screen_callbacks;
    HWND owned;
    LONG shows, violations;
} Guard;

/* The loader maps this section into both our worker and the hooked process. */
Guard guards[16] __attribute__((section(".shared"), shared)) = {0};
static HINSTANCE module;
typedef struct { Guard *state; HHOOK cbt_hook, call_hook; } Installed;
static Installed installed[16];

static Guard *matching(HWND hwnd, LPCWSTR title, BOOL creating) {
    WCHAR name[64], text[512];
    DWORD thread = GetCurrentThreadId();
    for (int i = 0; i < 16; ++i)
        if (guards[i].thread == thread) InterlockedIncrement(&guards[i].callbacks);
    if (!GetClassNameW(hwnd, name, 64) || wcscmp(name, L"screenClass")) return NULL;
    for (int i = 0; i < 16; ++i)
        if (guards[i].thread == thread) InterlockedIncrement(&guards[i].screen_callbacks);
    if (!title || IS_INTRESOURCE(title)) {
        GetWindowTextW(hwnd, text, 512);
        title = text;
    }
    for (int i = 0; i < 16; ++i) {
        if (guards[i].thread == thread && guards[i].token[0]) {
            if (guards[i].owned == hwnd || wcsstr(title, guards[i].token)) return &guards[i];
            if (creating && !guards[i].owned && !title[0]) {
                guards[i].owned = hwnd;
                return &guards[i];
            }
        }
    }
    return NULL;
}

static LONG_PTR utility_style(LONG_PTR style) {
    return (style & ~(WS_EX_APPWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE)) | WS_EX_TOOLWINDOW;
}

static int park_left(Guard *guard) {
    /* Use the target thread's DPI context and the entire virtual desktop. */
    return GetSystemMetrics(SM_XVIRTUALSCREEN) - guard->width - 100;
}

static LRESULT CALLBACK cbt(int code, WPARAM wp, LPARAM lp) {
    HWND hwnd = (HWND)wp;
    Guard *guard = NULL;
    if (code == HCBT_CREATEWND) {
        CBT_CREATEWNDW *created = (CBT_CREATEWNDW *)lp;
        guard = matching(hwnd, created->lpcs->lpszName, TRUE);
        if (guard) {
            created->lpcs->x = park_left(guard);
            created->lpcs->y = GetSystemMetrics(SM_YVIRTUALSCREEN);
            created->lpcs->cx = guard->width;
            created->lpcs->cy = guard->height;
            created->lpcs->dwExStyle = (DWORD)utility_style(created->lpcs->dwExStyle);
            InterlockedIncrement(&guard->intercepted);
        }
    } else if (code == HCBT_ACTIVATE && matching(hwnd, NULL, FALSE)) {
        return 1;  /* Keep the operator's existing foreground window. */
    } else if (code == HCBT_MOVESIZE && (guard = matching(hwnd, NULL, FALSE))) {
        RECT *bounds = (RECT *)lp;
        int left = park_left(guard), top = GetSystemMetrics(SM_YVIRTUALSCREEN);
        SetRect(bounds, left, top, left + guard->width, top + guard->height);
    }
    return CallNextHookEx(NULL, code, wp, lp);
}

static LRESULT CALLBACK call(int code, WPARAM wp, LPARAM lp) {
    if (code >= 0) {
        CWPSTRUCT *message = (CWPSTRUCT *)lp;
        if (message->message == WM_WINDOWPOSCHANGING) {
            Guard *guard = matching(message->hwnd, NULL, FALSE);
            if (guard) {
                WINDOWPOS *pos = (WINDOWPOS *)message->lParam;
                pos->x = park_left(guard); pos->y = GetSystemMetrics(SM_YVIRTUALSCREEN);
                pos->cx = guard->width; pos->cy = guard->height;
                pos->hwndInsertAfter = HWND_BOTTOM;
                pos->flags &= ~(SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER);
                pos->flags |= SWP_NOACTIVATE;
                LONG_PTR style = GetWindowLongPtrW(message->hwnd, GWL_EXSTYLE);
                LONG_PTR next = utility_style(style);
                if (style != next) SetWindowLongPtrW(message->hwnd, GWL_EXSTYLE, next);
                if (pos->flags & SWP_SHOWWINDOW) {
                    InterlockedIncrement(&guard->shows);
                    if (pos->x + pos->cx > GetSystemMetrics(SM_XVIRTUALSCREEN))
                        InterlockedIncrement(&guard->violations);
                }
                InterlockedIncrement(&guard->intercepted);
            }
        }
    }
    return CallNextHookEx(NULL, code, wp, lp);
}

__declspec(dllexport) BOOL InstallGuard(DWORD thread, LPCWSTR token,
                                      int left, int top, int width, int height) {
    if (!token || !token[0] || wcslen(token) >= 128) return FALSE;
    Guard *local_guard = NULL;
    Installed *slot = NULL;
    for (int i = 0; i < 16; ++i) if (!installed[i].state) { slot = &installed[i]; break; }
    if (!slot) return FALSE;
    for (int i = 0; i < 16; ++i) {
        if (InterlockedCompareExchange((LONG *)&guards[i].thread, (LONG)thread, 0) == 0) {
            local_guard = &guards[i]; break;
        }
    }
    if (!local_guard) return FALSE;
    wcscpy(local_guard->token, token);
    local_guard->left = left; local_guard->top = top;
    local_guard->width = width; local_guard->height = height;
    local_guard->intercepted = 0;
    local_guard->callbacks = local_guard->screen_callbacks = 0;
    local_guard->shows = local_guard->violations = 0;
    local_guard->owned = NULL;
    HHOOK cbt_hook = SetWindowsHookExW(WH_CBT, cbt, module, thread);
    HHOOK call_hook = SetWindowsHookExW(WH_CALLWNDPROC, call, module, thread);
    if (!cbt_hook || !call_hook) {
        if (cbt_hook) UnhookWindowsHookEx(cbt_hook);
        if (call_hook) UnhookWindowsHookEx(call_hook);
        local_guard->token[0] = 0; local_guard->thread = 0;
        return FALSE;
    }
    slot->state = local_guard; slot->cbt_hook = cbt_hook; slot->call_hook = call_hook;
    return TRUE;
}

__declspec(dllexport) LONG RemoveGuard(void) {
    LONG count = 0;
    for (int i = 0; i < 16; ++i) {
        Installed *slot = &installed[i];
        if (!slot->state) continue;
        UnhookWindowsHookEx(slot->cbt_hook);
        UnhookWindowsHookEx(slot->call_hook);
        count += slot->state->intercepted;
        slot->state->token[0] = 0;
        InterlockedExchange((LONG *)&slot->state->thread, 0);
        slot->state = NULL;
    }
    return count;
}

__declspec(dllexport) LONG CallbackCount(void) {
    LONG count = 0;
    for (int i = 0; i < 16; ++i) if (installed[i].state) count += installed[i].state->callbacks;
    return count;
}

__declspec(dllexport) LONG ScreenCallbackCount(void) {
    LONG count = 0;
    for (int i = 0; i < 16; ++i)
        if (installed[i].state) count += installed[i].state->screen_callbacks;
    return count;
}

__declspec(dllexport) LONG ShowCount(void) {
    LONG count = 0;
    for (int i = 0; i < 16; ++i) if (installed[i].state) count += installed[i].state->shows;
    return count;
}

__declspec(dllexport) LONG VisibleViolationCount(void) {
    LONG count = 0;
    for (int i = 0; i < 16; ++i)
        if (installed[i].state) count += installed[i].state->violations;
    return count;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) { module = instance; DisableThreadLibraryCalls(instance); }
    return TRUE;
}
