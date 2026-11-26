// 生成课程示例素材：一张 PNG + 一个 GIF。
// 编译: clang -fobjc-arc -framework Cocoa -framework ImageIO -o /tmp/mkdemo tools/mkdemo.m
// 用法: mkdemo <输出目录>
#import <Cocoa/Cocoa.h>
#import <ImageIO/ImageIO.h>

static const int W = 620;
static const int H = 360;

static NSBitmapImageRep *newCanvas(void) {
    NSBitmapImageRep *rep = [[NSBitmapImageRep alloc]
        initWithBitmapDataPlanes:NULL pixelsWide:W pixelsHigh:H bitsPerSample:8
                   samplesPerPixel:4 hasAlpha:YES isPlanar:NO
                   colorSpaceName:NSCalibratedRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
    [NSGraphicsContext saveGraphicsState];
    [NSGraphicsContext setCurrentContext:
        [NSGraphicsContext graphicsContextWithBitmapImageRep:rep]];
    return rep;
}

static void drawBackground(void) {
    [[NSColor colorWithCalibratedRed:0.08 green:0.09 blue:0.11 alpha:1] set];
    NSRectFill(NSMakeRect(0, 0, W, H));
    NSBezierPath *card = [NSBezierPath bezierPathWithRoundedRect:NSMakeRect(16, 16, W - 32, H - 32)
                                                         xRadius:22 yRadius:22];
    [[NSColor colorWithCalibratedRed:0.12 green:0.13 blue:0.16 alpha:1] set];
    [card fill];
}

static void drawText(NSString *text, CGFloat x, CGFloat y, CGFloat size, NSColor *color, BOOL bold) {
    NSString *fontName = bold ? @"PingFangSC-Semibold" : @"PingFangSC-Regular";
    NSFont *font = [NSFont fontWithName:fontName size:size] ?: [NSFont systemFontOfSize:size];
    [text drawAtPoint:NSMakePoint(x, y) withAttributes:@{
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: color,
    }];
}

static void drawKeycap(NSString *text, NSRect rect, BOOL hot) {
    NSBezierPath *p = [NSBezierPath bezierPathWithRoundedRect:rect xRadius:12 yRadius:12];
    NSColor *bg = hot ? [NSColor colorWithCalibratedRed:1.0 green:0.36 blue:0.24 alpha:1]
                      : [NSColor colorWithCalibratedRed:0.22 green:0.24 blue:0.30 alpha:1];
    [bg set];
    [p fill];

    NSFont *font = [NSFont fontWithName:@"PingFangSC-Semibold" size:34]
                   ?: [NSFont systemFontOfSize:34];
    NSSize size = [text sizeWithAttributes:@{NSFontAttributeName: font}];
    NSPoint origin = NSMakePoint(rect.origin.x + (rect.size.width - size.width) / 2,
                                 rect.origin.y + (rect.size.height - size.height) / 2);
    [text drawAtPoint:origin withAttributes:@{
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: [NSColor whiteColor],
    }];
}

static NSImage *renderKeysPNG(void) {
    NSBitmapImageRep *rep = newCanvas();
    drawBackground();
    drawText(@"移动 / 缩放 / 旋转", 48, H - 92, 32, [NSColor whiteColor], YES);
    drawText(@"选中物体后按这三个键，动鼠标调整，左键确认、右键取消", 48, H - 132, 17,
             [NSColor colorWithCalibratedWhite:0.65 alpha:1], NO);
    drawKeycap(@"G", NSMakeRect(58, 96, 110, 90), YES);
    drawKeycap(@"S", NSMakeRect(230, 96, 110, 90), NO);
    drawKeycap(@"R", NSMakeRect(402, 96, 110, 90), NO);
    drawText(@"移动", 92, 60, 16, [NSColor colorWithCalibratedWhite:0.6 alpha:1], NO);
    drawText(@"缩放", 264, 60, 16, [NSColor colorWithCalibratedWhite:0.6 alpha:1], NO);
    drawText(@"旋转", 436, 60, 16, [NSColor colorWithCalibratedWhite:0.6 alpha:1], NO);
    [NSGraphicsContext restoreGraphicsState];
    return [[NSImage alloc] initWithCGImage:rep.CGImage size:NSMakeSize(W, H)];
}

static CGImageRef renderShiftAFrame(int frame) {
    NSBitmapImageRep *rep = newCanvas();
    drawBackground();
    drawText(@"加一个新物体", 48, H - 92, 32, [NSColor whiteColor], YES);
    drawText(@"按住 Shift 不放，再按 A", 48, H - 132, 17,
             [NSColor colorWithCalibratedWhite:0.65 alpha:1], NO);

    drawKeycap(@"Shift", NSMakeRect(58, 110, 200, 84), frame % 6 < 3);
    drawText(@"+", 282, 132, 28, [NSColor colorWithCalibratedWhite:0.7 alpha:1], NO);
    drawKeycap(@"A", NSMakeRect(318, 110, 84, 84), frame % 3 == 0);

    // 左下角三个小点当进度感
    for (int i = 0; i < 3; i++) {
        NSColor *c = (i == frame % 3) ? [NSColor colorWithCalibratedRed:1 green:0.36 blue:0.24 alpha:1]
                                      : [NSColor colorWithCalibratedWhite:0.35 alpha:1];
        [c set];
        NSBezierPath *dot = [NSBezierPath bezierPathWithOvalInRect:NSMakeRect(58 + i * 24, 52, 10, 10)];
        [dot fill];
    }

    [NSGraphicsContext restoreGraphicsState];
    CGImageRef img = CGImageCreateCopy(rep.CGImage);
    return img;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSString *dir = argc > 1 ? [NSString stringWithUTF8String:argv[1]] : @"/tmp";
        NSFileManager *fm = [NSFileManager defaultManager];
        [fm createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];

        // 静态图
        NSImage *png = renderKeysPNG();
        NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithData:[png TIFFRepresentation]];
        NSData *data = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
        [data writeToFile:[dir stringByAppendingPathComponent:@"keys.png"] atomically:YES];

        // 动画 GIF
        NSString *gifPath = [dir stringByAppendingPathComponent:@"shift-a.gif"];
        CGImageDestinationRef dest = CGImageDestinationCreateWithURL(
            (__bridge CFURLRef)[NSURL fileURLWithPath:gifPath],
            CFSTR("com.compuserve.gif"), 6, NULL);
        if (dest) {
            CGImageDestinationSetProperties(dest, (__bridge CFDictionaryRef)@{
                (id)kCGImagePropertyGIFDictionary: @{(id)kCGImagePropertyGIFLoopCount: @0}
            });
            for (int i = 0; i < 6; i++) {
                CGImageRef frame = renderShiftAFrame(i);
                CGImageDestinationAddImage(dest, frame, (__bridge CFDictionaryRef)@{
                    (id)kCGImagePropertyGIFDictionary: @{(id)kCGImagePropertyGIFDelayTime: @0.25}
                });
                CGImageRelease(frame);
            }
            CGImageDestinationFinalize(dest);
            CFRelease(dest);
        }
        printf("wrote %s/keys.png and shift-a.gif\n", dir.UTF8String);
    }
    return 0;
}
