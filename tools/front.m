// 输出当前最前面的 App（不需要辅助功能权限）。
// 编译: clang -O2 -fobjc-arc -framework Foundation -framework AppKit -o bin/front tools/front.m
#import <Foundation/Foundation.h>
#import <AppKit/AppKit.h>

int main(void) {
    @autoreleasepool {
        NSRunningApplication *app = [[NSWorkspace sharedWorkspace] frontmostApplication];
        NSDictionary *info = @{
            @"name": app.localizedName ?: @"",
            @"bundle": app.bundleIdentifier ?: @"",
            @"pid": @(app.processIdentifier),
        };
        NSData *data = [NSJSONSerialization dataWithJSONObject:info options:0 error:nil];
        fwrite(data.bytes, 1, data.length, stdout);
        fputc('\n', stdout);
    }
    return 0;
}
