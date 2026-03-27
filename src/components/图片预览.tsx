import { Dialog, DialogContent } from "./ui/dialog";
import { Badge } from "./ui/badge";
import { ImageReference } from "./消息气泡";

interface 图片预览Props {
  isOpen: boolean;
  onClose: () => void;
  image: ImageReference | null;
}

export function 图片预览({ isOpen, onClose, image }: 图片预览Props) {
  if (!image) return null;

  return (
    <Dialog open={isOpen} onOpenChange={onClose}>
      <DialogContent className="max-w-[90vw] max-h-[90vh] p-0 overflow-hidden">
        {/* 图片显示区 */}
        <div className="relative flex items-center justify-center bg-white dark:bg-gray-900 p-4 min-h-[60vh]">
          <img
            src={`data:image/${image.image_type};base64,${image.base64_data}`}
            alt={`第${image.page_number}页 - 图片${image.image_index + 1}`}
            className="max-w-full max-h-[75vh] object-contain"
            onError={(e) => {
              // 图片加载失败时显示占位图
              console.error('图片加载失败:', image.image_id);
              e.currentTarget.alt = '图片加载失败';
              e.currentTarget.className = 'max-w-full max-h-[75vh] object-contain opacity-50';
            }}
          />
        </div>

        {/* 底部元信息栏 */}
        <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/80 to-transparent p-4 text-white">
          <div className="flex items-center gap-2 mb-2 flex-wrap">
            {/* 类型标签 */}
            {image.type && image.type !== "image" && (
              <Badge variant={image.type === "table" ? "default" : "secondary"} className="text-xs">
                {image.type === "table" ? "📊 表格" : "🧮 公式"}
              </Badge>
            )}

            {/* 页码信息 */}
            <span className="text-sm font-medium">第 {image.page_number} 页</span>

            {/* 关联引用 */}
            {image.referenced_by && image.referenced_by.length > 0 && (
              <div className="flex gap-1 items-center">
                <span className="text-xs opacity-80">引用:</span>
                {image.referenced_by.map((refId) => (
                  <span
                    key={refId}
                    className="bg-white/20 px-1.5 py-0.5 rounded text-xs font-medium hover:bg-white/30 transition-colors"
                  >
                    [{refId}]
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* 来源信息 */}
          {image.source_info && (
            <div className="text-xs opacity-80 mb-1">
              📄 {image.source_info}
            </div>
          )}

          {/* 表格标题 */}
          {image.caption && (
            <div className="text-xs mt-1 bg-blue-500/20 px-2 py-1 rounded inline-block">
              📋 {image.caption}
            </div>
          )}

          {/* 公式编号 */}
          {image.number && (
            <div className="text-xs mt-1 bg-purple-500/20 px-2 py-1 rounded inline-block">
              🔢 公式 {image.number}
            </div>
          )}

          {/* 图片尺寸信息 */}
          {image.width && image.height && (
            <div className="text-xs opacity-60 mt-1">
              尺寸: {image.width} × {image.height}
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
