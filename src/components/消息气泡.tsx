import { useState } from "react";
import { cn } from "./ui/utils";
import { Avatar, AvatarFallback, AvatarImage } from "./ui/avatar";
import { Badge } from "./ui/badge";
import { Bot, User, Wrench, FileText, Image as ImageIcon } from "lucide-react";
import { 引用上标 } from "./引用上标";
import { 图片预览 } from "./图片预览";
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import 'katex/dist/katex.min.css';

export interface ContentBlock {
  type: 'text' | 'image' | 'audio' | 'pdf';
  content: string;
  thumbnail?: string;
  transcription?: string;
  filename?: string;
  filesize?: number;
}

export interface Reference {
  id: number;
  text: string;
  source: string;
  page: number;
  chunk_id: number;
  source_info: string;
  images?: ImageReference[];  // 添加图片列表
}

export interface ImageReference {
  image_id: string;  // 图片唯一ID（新增）
  referenced_by: number[];  // 关联的引用ID列表（新增）
  page_number: number;
  image_index: number;
  base64_data: string;
  width: number;
  height: number;
  image_type: string;
  source_info: string;
  type?: "image" | "table" | "formula";  // ✅ 新增：资产类型
  caption?: string;  // ✅ 新增：表格标题
  number?: string;   // ✅ 新增：公式编号
}

export interface CrossFileRemark {
  reference_text: string;
  source_file: string;
  contents: Array<{
    page: number;
    content: string;
  }>;
}

export interface CrossFileHint {
  message: string;
  files: string[];
  original_files?: string[];  // 原始检索的文件名
}

export interface Message {
  id: string;
  role: 'user' | 'assistant' | 'tool';
  contentBlocks: ContentBlock[];
  references?: Reference[];
  imageReferences?: ImageReference[];  // 添加独立的图片引用列表
  crossFileRemarks?: CrossFileRemark[];  // 跨文件引用备注
  crossFileHint?: CrossFileHint;  // 跨文件检索提示
  timestamp: Date;
  isStreaming?: boolean;
}

interface 消息气泡Props {
  message: Message;
  onReferenceClick: (references: Reference[]) => void;
}

export function 消息气泡({ message, onReferenceClick }: 消息气泡Props) {
  const isUser = message.role === 'user';
  const isAssistant = message.role === 'assistant';
  const isTool = message.role === 'tool';

  // 图片预览状态
  const [previewImage, setPreviewImage] = useState<ImageReference | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);

  const renderAvatar = () => {
    if (isUser) {
      return (
        <Avatar className="w-8 h-8">
          <AvatarFallback>
            <User className="w-4 h-4" />
          </AvatarFallback>
        </Avatar>
      );
    } else if (isAssistant) {
      return (
        <Avatar className="w-8 h-8">
          <AvatarFallback className="bg-blue-500 text-white">
            <Bot className="w-4 h-4" />
          </AvatarFallback>
        </Avatar>
      );
    } else {
      return (
        <Avatar className="w-8 h-8">
          <AvatarFallback className="bg-orange-500 text-white">
            <Wrench className="w-4 h-4" />
          </AvatarFallback>
        </Avatar>
      );
    }
  };

  const renderContent = (block: ContentBlock, index: number) => {
    switch (block.type) {
      case 'text':

        
        // 先处理引用标记，再进行Markdown渲染
        const processContent = () => {
          const parts = block.content.split(/(\[\d+\])/g);

          return parts.map((part, i) => {
            const match = part.match(/\[(\d+)\]/);
            if (match) {
              if (message.references && message.references.length > 0) {
                // ✅ 使用id字段匹配引用，而非数组索引
                const refId = parseInt(match[1]);
                const ref = message.references.find(r => r.id === refId);

                if (ref) {
                  // 检查该引用是否有关联的图片
                  const hasImages = message.imageReferences?.some(img =>
                    img.referenced_by?.includes(refId)
                  );
                  const imageCount = message.imageReferences?.filter(img =>
                    img.referenced_by?.includes(refId)
                  ).length || 0;

                  return (
                    <span key={i} className="inline-flex items-center gap-0.5">
                      <引用上标
                        number={match[1]}
                        onClick={() => {
                          console.log('🖱️ 点击引用:', ref);
                          onReferenceClick([ref]);
                        }}
                      />
                      {/* 图片图标指示器 */}
                      {hasImages && (
                        <span
                          className="inline-flex items-center justify-center w-4 h-4 text-[10px] bg-green-500 text-white rounded-full cursor-pointer hover:bg-green-600 transition-colors relative"
                          onClick={(e) => {
                            e.stopPropagation();
                            // 滚动到第一张关联的图片
                            const firstImage = message.imageReferences?.find(img =>
                              img.referenced_by?.includes(refId)
                            );
                            if (firstImage) {
                              const imageElement = document.getElementById(`image-${firstImage.image_id}`);
                              if (imageElement) {
                                imageElement.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                                // 高亮效果
                                imageElement.classList.add('ring-2', 'ring-green-400');
                                setTimeout(() => {
                                  imageElement.classList.remove('ring-2', 'ring-green-400');
                                }, 2000);
                              }
                            }
                          }}
                          title={`${imageCount} 张关联图片，点击跳转`}
                        >
                          <ImageIcon className="w-2.5 h-2.5" />
                          {imageCount > 1 && (
                            <span className="absolute -top-1 -right-1 w-3 h-3 bg-red-500 rounded-full text-[8px] flex items-center justify-center">
                              {imageCount}
                            </span>
                          )}
                        </span>
                      )}
                    </span>
                  );
                }
              }

              // 如果没有引用数据，显示不可点击的引用标记
              return (
                <引用上标
                  key={i}
                  number={match[1]}
                  onClick={() => {
                    const refId = parseInt(match[1]);
                    console.log(`❌ 点击了无效引用 - 引用ID ${refId} 不存在于references数组中`);
                    console.log('当前references:', message.references);
                  }}
                  className="opacity-50 cursor-not-allowed"
                />
              );
            }

            // 对纯文本部分进行Markdown渲染
            if (part && !part.match(/\[\d+\]/)) {
              return (
                <ReactMarkdown
                  key={i}
                  remarkPlugins={[remarkGfm, remarkMath]}
                  rehypePlugins={[rehypeKatex]}
                  components={{
                    // 段落样式
                    p: ({ children }) => (
                      <span className="inline">
                        {children}
                      </span>
                    ),
                    // 代码块样式
                    code: ({ className, children, ...props }) => (
                      <code
                        className={cn(
                          "relative rounded bg-muted px-1 py-0.5 font-mono text-sm font-semibold",
                          className
                        )}
                        {...props}
                      >
                        {children}
                      </code>
                    ),
                    // 预格式化代码块
                    pre: ({ children }) => (
                      <pre className="overflow-x-auto rounded-lg bg-muted p-3 text-sm my-2">
                        {children}
                      </pre>
                    ),
                    // 列表样式
                    ul: ({ children }) => (
                      <ul className="my-2 ml-4 list-disc space-y-1">
                        {children}
                      </ul>
                    ),
                    ol: ({ children }) => (
                      <ol className="my-2 ml-4 list-decimal space-y-1">
                        {children}
                      </ol>
                    ),
                    // 强调样式
                    strong: ({ children }) => (
                      <strong className="font-semibold text-foreground">
                        {children}
                      </strong>
                    ),
                    // 标题样式
                    h1: ({ children }) => (
                      <h1 className="text-lg font-bold mb-2 mt-4 first:mt-0">{children}</h1>
                    ),
                    h2: ({ children }) => (
                      <h2 className="text-base font-semibold mb-2 mt-3 first:mt-0">{children}</h2>
                    ),
                    h3: ({ children }) => (
                      <h3 className="text-sm font-medium mb-1 mt-2 first:mt-0">{children}</h3>
                    ),
                  }}
                >
                  {part}
                </ReactMarkdown>
              );
            }

            return <span key={i}>{part}</span>;
          });
        };

        return (
          <div key={index} className="prose prose-sm max-w-none dark:prose-invert">
            <div className="space-y-1">
              {processContent()}
            </div>
          </div>
        );
      
      case 'image':
        return (
          <div key={index} className="mt-2">
            <img
              src={block.thumbnail || block.content}
              alt="上传的图片"
              className={cn(
                "max-w-sm rounded-lg border shadow-sm",
                isUser 
                  ? "border-blue-300 bg-blue-50/30" 
                  : "border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800"
              )}
            />
          </div>
        );
      
      case 'audio':
        return (
          <div key={index} className={cn(
            "mt-2 p-3 rounded-lg border",
            isUser 
              ? "bg-blue-600/10 border-blue-300/20" 
              : "bg-gray-50 dark:bg-gray-800/50 border-gray-200 dark:border-gray-700"
          )}>
            <div className="flex items-center gap-2 mb-2">
              <Badge variant="secondary" className="text-xs">🎙️ 音频</Badge>
              <span className={cn(
                "text-xs",
                isUser 
                  ? "text-blue-200" 
                  : "text-gray-500 dark:text-gray-400"
              )}>
                已转写
              </span>
            </div>
            {block.transcription && (
              <div className={cn(
                "text-sm leading-relaxed",
                isUser 
                  ? "text-white/90" 
                  : "text-gray-700 dark:text-gray-300"
              )}>
                <div className="relative">
                  <div className={cn(
                    "absolute left-0 top-0 w-1 h-full rounded-full",
                    isUser ? "bg-blue-300/50" : "bg-blue-500/30"
                  )} />
                  <div className="pl-4">
                    "{block.transcription}"
                  </div>
                </div>
              </div>
            )}
          </div>
        );
      
      case 'pdf':
        return (
          <div key={index} className={cn(
            "mt-2 p-3 rounded-lg border",
            isUser 
              ? "bg-red-50 border-red-200" 
              : "bg-red-50 dark:bg-red-900/10 border-red-200 dark:border-red-800"
          )}>
            <div className="flex items-center gap-3">
              <div className="flex items-center justify-center w-10 h-10 bg-red-500 rounded-lg shadow-sm">
                <FileText className="w-6 h-6 text-white" />
              </div>
              <div className="flex-1">
                <div className={cn(
                  "font-medium text-sm",
                  isUser 
                    ? "text-red-800" 
                    : "text-red-700 dark:text-red-300"
                )}>
                  {block.filename || 'PDF文档'}
                </div>
                {block.filesize && (
                  <div className={cn(
                    "text-xs",
                    isUser 
                      ? "text-red-600" 
                      : "text-red-600 dark:text-red-400"
                  )}>
                    {(block.filesize / 1024).toFixed(1)} KB
                  </div>
                )}
              </div>
            </div>
          </div>
        );
      
      default:
        return <div key={index}>{block.content}</div>;
    }
  };

  return (
    <div className={cn(
      "flex gap-3 mb-4",
      isUser && "flex-row-reverse"
    )}>
      {renderAvatar()}
      
      <div 
        className={cn(
          "max-w-[70%] rounded-lg px-4 py-3",
          isUser && "bg-blue-500 text-white ml-auto",
          isAssistant && "bg-white text-gray-900 border border-gray-200 shadow-md",
          isTool && "bg-orange-50 border-orange-200 text-orange-900"
        )}
      >
        {/* 角色标识 */}
        {!isUser && (
          <div className="flex items-center gap-2 mb-2">
            <Badge variant="secondary" className={cn(
              "text-xs",
              isAssistant 
                ? "bg-blue-100 text-blue-700 border-blue-200 dark:bg-blue-900/20 dark:text-blue-300 dark:border-blue-800" 
                : "bg-orange-100 text-orange-700 border-orange-200 dark:bg-orange-900/20 dark:text-orange-300 dark:border-orange-800"
            )}>
              {isAssistant ? "助手" : "工具"}
            </Badge>
            <span className="text-xs text-gray-500 dark:text-gray-400">
              {message.timestamp.toLocaleTimeString()}
            </span>
          </div>
        )}

        {/* 跨文件检索提示 */}
        {message.crossFileHint && (
          <div className="mb-3 p-2 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg">
            <div className="flex items-start gap-2 text-sm text-blue-700 dark:text-blue-300">
              <span className="animate-pulse">🔗</span>
              <span className="whitespace-pre-line">{message.crossFileHint.message}</span>
            </div>
          </div>
        )}

        {/* 内容块 */}
        <div className="space-y-2">
          {message.contentBlocks.map((block, index) => renderContent(block, index))}
        </div>

        {/* 图片引用展示 - 混合方式 */}
        {message.imageReferences && message.imageReferences.length > 0 && (
          <div className="mt-4 space-y-3">
            <div className="text-xs text-gray-500 dark:text-gray-400 font-medium border-t pt-2">
              📎 相关图片 ({message.imageReferences.length})
            </div>
            <div className="grid grid-cols-2 gap-2">
              {message.imageReferences.map((imgRef, idx) => (
                <div
                  key={imgRef.image_id || idx}
                  id={`image-${imgRef.image_id}`}
                  className="group relative cursor-pointer rounded-lg overflow-hidden border border-gray-200 dark:border-gray-700 hover:border-blue-400 dark:hover:border-blue-500 transition-all"
                  onClick={() => {
                    // 点击图片时打开预览模态框
                    setPreviewImage(imgRef);
                    setPreviewOpen(true);
                  }}
                >
                  {/* ✅ 新增：类型标签 */}
                  {imgRef.type && imgRef.type !== "image" && (
                    <div className="absolute top-2 left-2 z-10">
                      <Badge
                        variant={imgRef.type === "table" ? "default" : "secondary"}
                        className="text-xs"
                      >
                        {imgRef.type === "table" ? "📊 表格" : "🧮 公式"}
                        {imgRef.type === "formula" && imgRef.number && ` (${imgRef.number})`}
                      </Badge>
                    </div>
                  )}

                  <img
                    src={`data:image/${imgRef.image_type};base64,${imgRef.base64_data}`}
                    alt={`引用图片 ${idx + 1}`}
                    className="w-full h-auto object-cover group-hover:scale-105 transition-transform"
                  />

                  <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/60 to-transparent p-2">
                    {/* ✅ 新增：表格标题展示 */}
                    {imgRef.type === "table" && imgRef.caption && (
                      <div className="text-xs text-white mb-1 truncate">
                        {imgRef.caption}
                      </div>
                    )}

                    <div className="flex items-center justify-between text-xs text-white font-medium">
                      <span>第{imgRef.page_number}页</span>
                      {/* 显示关联的引用标记 */}
                      {imgRef.referenced_by && imgRef.referenced_by.length > 0 && (
                        <div className="flex gap-1">
                          {imgRef.referenced_by.map((refId) => (
                            <span
                              key={refId}
                              className="bg-white/20 backdrop-blur-sm px-1.5 py-0.5 rounded text-[10px]"
                            >
                              [{refId}]
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* 跨文件引用备注 - 优先显示图片 */}
        {message.crossFileRemarks && message.crossFileRemarks.length > 0 && (
          <div className="mt-4 pt-4 border-t border-gray-200 dark:border-gray-700">
            <div className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400 mb-3">
              <span>📎</span>
              <span className="font-medium">跨文件引用备注</span>
              <span className="text-xs bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded-full">
                {message.crossFileRemarks.length} 条
              </span>
            </div>

            <div className="space-y-3">
              {message.crossFileRemarks.map((remark, idx) => (
                <div key={idx} className="border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden">
                  {/* 标题 */}
                  <div className="flex items-center gap-3 p-3 bg-gray-50 dark:bg-gray-800">
                    <div className="w-8 h-8 bg-blue-100 dark:bg-blue-900/30 rounded-lg flex items-center justify-center">
                      <FileText className="w-4 h-4 text-blue-600 dark:text-blue-400" />
                    </div>
                    <div>
                      <div className="font-medium text-sm text-gray-800 dark:text-gray-200">
                        {remark.reference_text}
                      </div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">
                        {remark.source_file}
                      </div>
                    </div>
                  </div>
                  {/* 内容区域 - 优先显示图片，否则显示文本 */}
                  <div className="p-3 bg-white dark:bg-gray-900">
                    {remark.images && remark.images.length > 0 ? (
                      /* 图片网格展示 */
                      <div className="grid grid-cols-2 gap-2">
                        {remark.images.map((img, imgIdx) => (
                          <div
                            key={img.id || imgIdx}
                            className="group relative cursor-pointer rounded-lg overflow-hidden border border-gray-200 dark:border-gray-700 hover:border-blue-400 dark:hover:border-blue-500 transition-all"
                            onClick={() => {
                              setPreviewImage({
                                base64_data: img.base64_data,
                                page_number: img.page_number,
                                image_type: 'jpeg'
                              });
                              setPreviewOpen(true);
                            }}
                          >
                            <img
                              src={`data:image/jpeg;base64,${img.base64_data}`}
                              alt={`跨文件引用图片 ${imgIdx + 1}`}
                              className="w-full h-auto object-cover group-hover:scale-105 transition-transform"
                            />
                            <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/60 to-transparent p-2">
                              <div className="text-xs text-white font-medium">
                                第{img.page_number}页
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      /* 原有文本展示 */
                      <div className="space-y-3">
                        {remark.contents.map((item, contentIdx) => (
                          <div key={contentIdx} className="relative">
                            <div className="inline-block px-2 py-0.5 bg-gray-100 dark:bg-gray-700 rounded text-xs text-gray-500 dark:text-gray-400 mb-2">
                              P.{item.page}
                            </div>
                            <div className="pl-3 border-l-2 border-blue-200 dark:border-blue-800 text-sm text-gray-700 dark:text-gray-300 whitespace-pre-wrap">
                              {item.content}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* 流式输出骨架屏 */}
        {message.isStreaming && (
          <div className="flex items-center gap-1 mt-2">
            <div className="w-2 h-2 bg-blue-500 rounded-full animate-pulse"></div>
            <div className="w-2 h-2 bg-blue-500 rounded-full animate-pulse" style={{ animationDelay: '0.2s' }}></div>
            <div className="w-2 h-2 bg-blue-500 rounded-full animate-pulse" style={{ animationDelay: '0.4s' }}></div>
          </div>
        )}

        {/* 图片预览模态框 */}
        <图片预览
          isOpen={previewOpen}
          onClose={() => setPreviewOpen(false)}
          image={previewImage}
        />
      </div>
    </div>
  );
}