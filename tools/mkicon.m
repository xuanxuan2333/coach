// 生成「陪练」的 App 图标（1024x1024 PNG）。
// 编译: clang -fobjc-arc -framework Cocoa -o /tmp/mkicon /tmp/mkicon.m && /tmp/mkicon /tmp/icon.png
#import <Cocoa/Cocoa.h>
#import <AppKit/AppKit.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSString *out = argc > 1 ? [NSString stringWithUTF8String:argv[1]] : @"/tmp/icon.png";
        const int S = 1024;

        NSBitmapImageRep *rep = [[NSBitmapImageRep alloc]
            initWithBitmapDataPlanes:NULL pixelsWide:S pixelsHigh:S bitsPerSample:8
                       samplesPerPixel:4 hasAlpha:YES isPlanar:NO
                       colorSpaceName:NSCalibratedRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
        NSGraphicsContext *ctx = [NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
        [NSGraphicsContext saveGraphicsState];
        [NSGraphicsContext setCurrentContext:ctx];

        [[NSColor clearColor] set];
        NSRectFill(NSMakeRect(0, 0, S, S));

        NSRect rect = NSMakeRect(56, 56, S - 112, S - 112);
        NSBezierPath *rounded = [NSBezierPath bezierPathWithRoundedRect:rect
                                                                xRadius:224 yRadius:224];
        NSGradient *grad = [[NSGradient alloc]
            initWithStartingColor:[NSColor colorWithCalibratedRed:1.00 green:0.44 blue:0.36 alpha:1.0]
                      endingColor:[NSColor colorWithCalibratedRed:0.83 green:0.13 blue:0.12 alpha:1.0]];
        [grad drawInBezierPath:rounded angle:-70];

        // 右上角一点高光
        [[NSColor colorWithCalibratedWhite:1.0 alpha:0.14] set];
        NSBezierPath *glow = [NSBezierPath bezierPathWithOvalInRect:NSMakeRect(600, 600, 520, 520)];
        [glow fill];

        // 白色「陪」字
        NSFont *font = [NSFont fontWithName:@"PingFangSC-Semibold" size:560];
        if (!font) font = [NSFont systemFontOfSize:560 weight:NSFontWeightSemibold];
        NSDictionary *attrs = @{
            NSFontAttributeName: font,
            NSForegroundColorAttributeName: [NSColor whiteColor],
        };
        NSSize size = [@"陪" sizeWithAttributes:attrs];
        NSPoint p = NSMakePoint((S - size.width) / 2.0, (S - size.height) / 2.0 + 6);
        [@"陪" drawAtPoint:p withAttributes:attrs];

        [NSGraphicsContext restoreGraphicsState];

        NSData *png = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
        [png writeToFile:out atomically:YES];
        printf("wrote %s\n", out.UTF8String);
    }
    return 0;
}
