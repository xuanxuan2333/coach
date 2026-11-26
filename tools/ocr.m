// 屏幕文字识别（macOS 自带 Vision 框架 · 离线 · 中英文都准）
// 编译: clang -O2 -fobjc-arc -framework Foundation -framework Vision -framework ImageIO -o bin/ocr tools/ocr.m
// 用法: ocr <图片路径> [--min-conf 0.3] [--langs zh-Hans,en-US]
// 输出: 一行 JSON 数组，每项 {"text","conf","x","y","w","h"}
//       坐标为归一化值(0~1)，原点左上角。

#import <Foundation/Foundation.h>
#import <Vision/Vision.h>
#import <ImageIO/ImageIO.h>

static void fail(NSString *msg) {
    fprintf(stderr, "%s\n", msg.UTF8String);
    exit(1);
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc < 2) fail(@"usage: ocr <image> [--min-conf 0.3] [--langs zh-Hans,en-US]");

        NSString *path = [NSString stringWithUTF8String:argv[1]];
        float minConf = 0.30f;
        NSArray *langs = @[@"zh-Hans", @"en-US"];

        for (int i = 2; i < argc; i++) {
            NSString *a = [NSString stringWithUTF8String:argv[i]];
            if ([a isEqualToString:@"--min-conf"] && i + 1 < argc) {
                minConf = atof(argv[++i]);
            } else if ([a isEqualToString:@"--langs"] && i + 1 < argc) {
                langs = [[NSString stringWithUTF8String:argv[++i]] componentsSeparatedByString:@","];
            }
        }

        NSURL *url = [NSURL fileURLWithPath:path];
        CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)url, NULL);
        if (!src) fail([NSString stringWithFormat:@"cannot read image: %@", path]);
        CGImageRef cg = CGImageSourceCreateImageAtIndex(src, 0, NULL);
        if (!cg) fail(@"cannot decode image");

        VNRecognizeTextRequest *req = [[VNRecognizeTextRequest alloc] init];
        req.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
        req.usesLanguageCorrection = NO;
        req.recognitionLanguages = langs;
        req.revision = VNRecognizeTextRequestRevision3;

        VNImageRequestHandler *handler =
            [[VNImageRequestHandler alloc] initWithCGImage:cg options:@{}];
        NSError *err = nil;
        if (![handler performRequests:@[req] error:&err]) {
            fail([NSString stringWithFormat:@"vision failed: %@", err.localizedDescription]);
        }

        NSMutableArray *out = [NSMutableArray array];
        for (VNRecognizedTextObservation *obs in req.results) {
            VNRecognizedText *cand = [[obs topCandidates:1] firstObject];
            if (!cand) continue;
            if (cand.confidence < minConf) continue;
            CGRect bb = obs.boundingBox;  // 归一化，原点左下
            [out addObject:@{
                @"text": cand.string,
                @"conf": @(cand.confidence),
                @"x": @(bb.origin.x),
                @"y": @(1.0 - CGRectGetMaxY(bb)),
                @"w": @(bb.size.width),
                @"h": @(bb.size.height),
            }];
        }

        NSData *data = [NSJSONSerialization dataWithJSONObject:out options:0 error:&err];
        if (!data) fail(@"json failed");
        fwrite(data.bytes, 1, data.length, stdout);
        fputc('\n', stdout);
        CGImageRelease(cg);
        CFRelease(src);
    }
    return 0;
}
