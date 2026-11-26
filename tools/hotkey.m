// 全局快捷键：⌃⌥⌘H，通知陪练浮窗折叠/展开。
// 编译：clang -O2 -o bin/hotkey tools/hotkey.m -framework Carbon
// 用法：bin/hotkey <陪练进程 pid>，按下快捷键时给该进程发 SIGUSR1。
//
// 选这个组合的原因：IDEA / VS Code / 浏览器 / 系统默认都没有占用
// ⌃⌥⌘H（⌃⌘H 是「隐藏其他」，⌃⌘Space 是表情，都不冲突）。

#import <Carbon/Carbon.h>

// Carbon 的事件循环在 64 位 SDK 里没有直接暴露头文件，符号在 Carbon 框架里
extern void RunApplicationEventLoop(void);
#import <signal.h>
#import <stdio.h>
#import <stdlib.h>

static pid_t g_target = 0;

static void on_watch(CFRunLoopTimerRef timer, void *info) {
    // 陪练进程没了就自己退出，别留孤儿进程
    if (g_target > 0 && kill(g_target, 0) != 0) {
        CFRunLoopStop(CFRunLoopGetMain());
    }
}

static OSStatus on_hotkey(EventHandlerCallRef next_handler, EventRef event, void *user_data) {
    if (getenv("COACH_HOTKEY_DEBUG")) {
        FILE *log = fopen("/tmp/coach-hotkey.log", "a");
        if (log) {
            fprintf(log, "fire\n");
            fclose(log);
        }
    }
    if (g_target > 0) {
        kill(g_target, SIGUSR1);
    }
    return noErr;
}

int main(int argc, char *argv[]) {
    if (argc < 2) {
        return 2;
    }
    g_target = (pid_t)atoi(argv[1]);
    if (g_target <= 0) {
        return 2;
    }

    EventTypeSpec spec = { kEventClassKeyboard, kEventHotKeyPressed };
    InstallApplicationEventHandler(&on_hotkey, 1, &spec, NULL, NULL);

    EventHotKeyID hotkey = { 'CchT', 1 };
    EventHotKeyRef ref = NULL;
    OSStatus err = RegisterEventHotKey(kVK_ANSI_H, cmdKey | optionKey | controlKey,
                                       hotkey, GetApplicationEventTarget(), 0, &ref);
    if (err != noErr) {
        return 1;
    }

    CFRunLoopTimerContext ctx = { 0, NULL, NULL, NULL, NULL };
    CFRunLoopTimerRef timer = CFRunLoopTimerCreate(
        kCFAllocatorDefault, CFAbsoluteTimeGetCurrent() + 5.0, 5.0, 0, 0, on_watch, &ctx);
    CFRunLoopAddTimer(CFRunLoopGetCurrent(), timer, kCFRunLoopDefaultMode);

    // Carbon 的全局热键要靠应用事件循环派发，CFRunLoopRun 收不到
    RunApplicationEventLoop();
    return 0;
}
