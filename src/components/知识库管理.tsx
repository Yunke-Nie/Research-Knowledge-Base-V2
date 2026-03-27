import React, { useState, useEffect, useRef } from "react";
import { chatAPI } from "../api/chat";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter
} from "./ui/dialog";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Textarea } from "./ui/textarea";
import { ScrollArea } from "./ui/scroll-area";
import { Badge } from "./ui/badge";
import { Alert, AlertDescription } from "./ui/alert";
import { Progress } from "./ui/progress";
import {
  Plus,
  Trash2,
  Upload,
  Database,
  FileText,
  Loader2,
  AlertCircle,
  CheckCircle,
  Folder,
  Files,
  FolderOpen
} from "lucide-react";
import { cn } from "./ui/utils";

interface KnowledgeBase {
  kb_id: string;
  kb_name: string;
  description: string;
  document_count?: number;
}

interface Document {
  doc_id: string;
  filename: string;
  upload_time: string;
  chunk_count: number;
}

interface BatchUploadStatus {
  total: number;
  completed: number;
  failed: number;
  current: string;
  currentProgress: number;
  isUploading: boolean;
  errors: string[];
}

interface 知识库管理Props {
  isOpen: boolean;
  onClose: () => void;
  currentKB?: string;
  onKBChange?: (kb_id: string) => void;
}

export function 知识库管理({ isOpen, onClose, currentKB, onKBChange }: 知识库管理Props) {
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  const [selectedKB, setSelectedKB] = useState<string | null>(null);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // 创建知识库对话框
  const [createDialogOpen, setCreateDialogOpen] = useState(false);
  const [newKBName, setNewKBName] = useState("");
  const [newKBID, setNewKBID] = useState("");
  const [newKBDesc, setNewKBDesc] = useState("");

  // 上传文档
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadStatus, setUploadStatus] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const multiFileInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);

  // 批量上传状态
  const [batchStatus, setBatchStatus] = useState<BatchUploadStatus>({
    total: 0,
    completed: 0,
    failed: 0,
    current: '',
    currentProgress: 0,
    isUploading: false,
    errors: []
  });

  // 向量化预览
  const [vectorPreviewOpen, setVectorPreviewOpen] = useState(false);
  const [vectorPreview, setVectorPreview] = useState<any>(null);
  const [loadingVectorPreview, setLoadingVectorPreview] = useState(false);

  // 加载知识库列表
  useEffect(() => {
    if (isOpen) {
      loadKnowledgeBases();
    }
  }, [isOpen]);

  // 加载选中知识库的文档
  useEffect(() => {
    if (selectedKB) {
      loadDocuments(selectedKB);
    } else {
      setDocuments([]);
    }
  }, [selectedKB]);

  const loadKnowledgeBases = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await chatAPI.getKnowledgeBases();
      setKnowledgeBases(response.map(kb => ({
        kb_id: kb.kb_id,
        kb_name: kb.kb_name,
        description: kb.description || "",
        document_count: 0
      })));

      if (currentKB && response.some(kb => kb.kb_id === currentKB)) {
        setSelectedKB(currentKB);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载知识库列表失败');
      console.error('加载知识库失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const loadDocuments = async (kb_id: string) => {
    try {
      const response = await chatAPI.getDocuments(kb_id);
      setDocuments(response.documents || []);
    } catch (err) {
      console.error('加载文档列表失败:', err);
      setDocuments([]);
    }
  };

  const handleCreateKB = async () => {
    if (!newKBName.trim() || !newKBID.trim()) {
      setError('知识库名称和ID不能为空');
      return;
    }

    setLoading(true);
    setError(null);
    try {
      await chatAPI.createKnowledgeBase(newKBID.trim(), newKBName.trim(), newKBDesc.trim());
      setSuccess('知识库创建成功');
      setCreateDialogOpen(false);
      setNewKBName("");
      setNewKBID("");
      setNewKBDesc("");
      loadKnowledgeBases();
    } catch (err) {
      setError(err instanceof Error ? err.message : '创建知识库失败');
      console.error('创建知识库失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteKB = async (kb_id: string) => {
    if (!confirm(`确定要删除知识库 "${kb_id}" 吗？此操作不可撤销。`)) {
      return;
    }

    setLoading(true);
    setError(null);
    try {
      await chatAPI.deleteKnowledgeBase(kb_id);
      setSuccess('知识库删除成功');
      if (selectedKB === kb_id) {
        setSelectedKB(null);
      }
      loadKnowledgeBases();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除知识库失败');
      console.error('删除知识库失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleUploadFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file || !selectedKB) return;

    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('仅支持 PDF 文件');
      return;
    }

    setUploading(true);
    setUploadProgress(0);
    setUploadStatus('读取文件...');
    setError(null);

    try {
      const reader = new FileReader();
      reader.onload = async (e) => {
        const fileData = e.target?.result as string;
        const fileSizeMB = file.size / (1024 * 1024);

        try {
          if (fileSizeMB < 1) {
            setUploadStatus('上传中...');
            const result = await chatAPI.uploadDocumentToKB(selectedKB, fileData, file.name);

            if (result.success) {
              setSuccess(`文档上传成功：${result.chunk_count} 个文本块`);
              loadDocuments(selectedKB);
            } else {
              setError('文档上传失败');
            }
          } else {
            setUploadStatus('异步上传中...');
            const result = await chatAPI.uploadDocumentToKBAsync(selectedKB, fileData, file.name);

            if (result.success && result.task_id) {
              setUploadStatus('后台处理中...');

              for await (const progress of chatAPI.streamTaskProgress(result.task_id)) {
                if (progress.type === 'progress') {
                  setUploadProgress(progress.progress || 0);
                  setUploadStatus(progress.step || '处理中...');
                } else if (progress.type === 'completed') {
                  setSuccess('文档上传并索引成功');
                  setUploadProgress(100);
                  loadDocuments(selectedKB);
                  break;
                } else if (progress.type === 'error') {
                  throw new Error(progress.error || '处理失败');
                }
              }
            }
          }
        } catch (err) {
          setError(err instanceof Error ? err.message : '上传文档失败');
          console.error('上传文档失败:', err);
        } finally {
          setUploading(false);
          setUploadProgress(0);
          setUploadStatus('');
          if (fileInputRef.current) {
            fileInputRef.current.value = '';
          }
        }
      };

      reader.readAsDataURL(file);
    } catch (err) {
      setError(err instanceof Error ? err.message : '读取文件失败');
      setUploading(false);
    }
  };

  const handleDeleteDocument = async (doc_id: string) => {
    if (!selectedKB) return;

    if (!confirm('确定要删除这个文档吗？')) {
      return;
    }

    try {
      await chatAPI.deleteDocument(selectedKB, doc_id);
      setSuccess('文档删除成功');
      loadDocuments(selectedKB);
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除文档失败');
      console.error('删除文档失败:', err);
    }
  };

  const handleSelectKB = (kb_id: string) => {
    setSelectedKB(kb_id);
    if (onKBChange) {
      onKBChange(kb_id);
    }
  };

  const handleShowVectorPreview = async () => {
    if (!selectedKB) {
      setError('请先选择一个知识库');
      return;
    }

    setLoadingVectorPreview(true);
    setError(null);
    setSuccess(null);

    try {
      console.log('[UI] 开始加载向量预览，知识库:', selectedKB);
      const preview = await chatAPI.getVectorPreview(selectedKB, 10);
      console.log('[UI] 向量预览加载成功');
      setVectorPreview(preview);
      setVectorPreviewOpen(true);
    } catch (err) {
      const errorMsg = err instanceof Error ? err.message : '加载向量预览失败';
      console.error('[UI] 向量预览错误:', errorMsg);

      // 提供诊断建议
      if (errorMsg.includes('404') || errorMsg.includes('未找到')) {
        setError(`无法连接到向量预览端点。诊断步骤:\n1. 检查后端服务是否在 http://localhost:8030 运行\n2. 查看后端日志检查初始化状态\n3. 确保OpenAI API密钥配置正确\n\n错误详情: ${errorMsg}`);
      } else if (errorMsg.includes('500')) {
        setError(`后端服务内部错误。请查看后端日志获取详情。\n错误: ${errorMsg}`);
      } else {
        setError(`加载向量预览失败: ${errorMsg}`);
      }
    } finally {
      setLoadingVectorPreview(false);
    }
  };

  // 辅助函数：读取文件为base64
  const readFileAsBase64 = (file: File): Promise<string> => {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const base64 = reader.result as string;
        const base64Data = base64.split(',')[1];
        resolve(base64Data);
      };
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  };

  // 批量上传核心逻辑
  const handleBatchUpload = async (files: File[]) => {
    if (!selectedKB) {
      setError('请先选择知识库');
      return;
    }

    setBatchStatus({
      total: files.length,
      completed: 0,
      failed: 0,
      current: '',
      currentProgress: 0,
      isUploading: true,
      errors: []
    });

    const errors: string[] = [];

    for (let i = 0; i < files.length; i++) {
      const file = files[i];

      try {
        setBatchStatus(prev => ({
          ...prev,
          current: file.name,
          currentProgress: 0
        }));

        const fileData = await readFileAsBase64(file);
        const fileSizeMB = file.size / (1024 * 1024);

        if (fileSizeMB < 1) {
          await chatAPI.uploadDocumentToKB(selectedKB, fileData, file.name);

          setBatchStatus(prev => ({
            ...prev,
            completed: prev.completed + 1,
            currentProgress: 100
          }));
        } else {
          const result = await chatAPI.uploadDocumentToKBAsync(selectedKB, fileData, file.name);

          if (result.success && result.task_id) {
            for await (const progress of chatAPI.streamTaskProgress(result.task_id)) {
              if (progress.type === 'progress') {
                setBatchStatus(prev => ({
                  ...prev,
                  currentProgress: progress.progress || 0
                }));
              } else if (progress.type === 'completed') {
                setBatchStatus(prev => ({
                  ...prev,
                  completed: prev.completed + 1,
                  currentProgress: 100
                }));
                break;
              } else if (progress.type === 'error') {
                throw new Error(progress.error || '上传失败');
              }
            }
          }
        }

      } catch (err: any) {
        console.error(`上传文件 ${file.name} 失败:`, err);
        errors.push(`${file.name}: ${err.message}`);

        setBatchStatus(prev => ({
          ...prev,
          failed: prev.failed + 1,
          errors: [...prev.errors, `${file.name}: ${err.message}`]
        }));
      }
    }

    setBatchStatus(prev => ({
      ...prev,
      isUploading: false,
      current: ''
    }));

    const successCount = files.length - errors.length;
    if (errors.length === 0) {
      setSuccess(`批量上传成功！共上传 ${successCount} 个文件`);
    } else {
      setError(`批量上传完成：成功 ${successCount} 个，失败 ${errors.length} 个`);
    }

    await loadDocuments(selectedKB);
  };

  // 处理多文件选择
  const handleMultiFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []);
    const pdfFiles = files.filter(f => f.name.toLowerCase().endsWith('.pdf'));

    if (pdfFiles.length === 0) {
      setError('未选择有效的PDF文件');
      return;
    }

    handleBatchUpload(pdfFiles);
    event.target.value = '';
  };

  // 处理文件夹选择
  const handleFolderChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []);
    const pdfFiles = files.filter(f => f.name.toLowerCase().endsWith('.pdf'));

    if (pdfFiles.length === 0) {
      setError('该文件夹中没有找到PDF文件');
      return;
    }

    handleBatchUpload(pdfFiles);
    event.target.value = '';
  };

  return (
    <>
      <Dialog open={isOpen} onOpenChange={onClose}>
        <DialogContent className="sm:max-w-6xl w-full max-h-[85vh] flex flex-col">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Database className="w-5 h-5" />
              知识库管理
            </DialogTitle>
            <DialogDescription>
              创建知识库、上传文档、管理知识库内容
            </DialogDescription>
          </DialogHeader>

          {/* 消息提示 */}
          {error && (
            <Alert variant="destructive" className="mb-2 py-2 px-3">
              <AlertCircle className="h-3 w-3" />
              <AlertDescription className="text-xs leading-none">{error}</AlertDescription>
            </Alert>
          )}

          {success && (
            <Alert className="mb-2 py-2 px-3 border-green-500 text-green-600">
              <CheckCircle className="h-3 w-3" />
              <AlertDescription className="text-xs leading-none">{success}</AlertDescription>
            </Alert>
          )}

          <div className="flex gap-4 flex-1 min-h-0">
            {/* 左侧：知识库列表 */}
            <div className="w-1/4 flex flex-col border-r pr-4">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-medium">知识库列表</h3>
                <Button
                  size="sm"
                  onClick={() => setCreateDialogOpen(true)}
                  disabled={loading}
                >
                  <Plus className="w-4 h-4 mr-1" />
                  新建
                </Button>
              </div>

              <ScrollArea className="flex-1">
                {loading && knowledgeBases.length === 0 ? (
                  <div className="flex items-center justify-center py-8">
                    <Loader2 className="w-6 h-6 animate-spin text-muted-foreground" />
                  </div>
                ) : knowledgeBases.length === 0 ? (
                  <div className="text-center py-8 text-muted-foreground text-sm">
                    <Folder className="w-12 h-12 mx-auto mb-2 opacity-50" />
                    <p>暂无知识库</p>
                    <p className="text-xs mt-1">点击"新建"创建第一个知识库</p>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {knowledgeBases.map((kb) => (
                      <div
                        key={kb.kb_id}
                        className={cn(
                          "p-3 rounded-lg border cursor-pointer transition-all",
                          selectedKB === kb.kb_id
                            ? "bg-primary/10 border-primary"
                            : "hover:bg-accent"
                        )}
                        onClick={() => handleSelectKB(kb.kb_id)}
                      >
                        <div className="flex items-start justify-between">
                          <div className="flex-1 min-w-0">
                            <h4 className="font-medium truncate">{kb.kb_name}</h4>
                            <p className="text-xs text-muted-foreground mt-1 truncate">
                              {kb.kb_id}
                            </p>
                            {kb.description && (
                              <p className="text-xs text-muted-foreground mt-1">
                                {kb.description}
                              </p>
                            )}
                          </div>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="h-6 w-6 p-0 ml-2"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteKB(kb.kb_id);
                            }}
                          >
                            <Trash2 className="w-3 h-3 text-destructive" />
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </ScrollArea>
            </div>

            {/* 右侧：文档列表 */}
            <div className="flex-1 flex flex-col min-w-0">
              {selectedKB ? (
                <>
                  <div className="flex items-center justify-between mb-4">
                    <div>
                      <h3 className="text-sm font-medium">文档列表</h3>
                      <p className="text-xs text-muted-foreground mt-1">
                        知识库：{knowledgeBases.find(kb => kb.kb_id === selectedKB)?.kb_name}
                      </p>
                    </div>
                    <div className="flex gap-2">
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".pdf"
                        onChange={handleUploadFile}
                        className="hidden"
                      />
                      <input
                        ref={multiFileInputRef}
                        type="file"
                        accept=".pdf"
                        multiple
                        onChange={handleMultiFileChange}
                        className="hidden"
                      />
                      <input
                        ref={folderInputRef}
                        type="file"
                        accept=".pdf"
                        webkitdirectory=""
                        directory=""
                        multiple
                        onChange={handleFolderChange}
                        className="hidden"
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={handleShowVectorPreview}
                        disabled={loadingVectorPreview}
                      >
                        {loadingVectorPreview ? (
                          <>
                            <Loader2 className="w-4 h-4 mr-1 animate-spin" />
                            加载中
                          </>
                        ) : (
                          <>
                            <Database className="w-4 h-4 mr-1" />
                            查看向量
                          </>
                        )}
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => fileInputRef.current?.click()}
                        disabled={uploading}
                      >
                        {uploading ? (
                          <>
                            <Loader2 className="w-4 h-4 mr-1 animate-spin" />
                            {uploadStatus}
                          </>
                        ) : (
                          <>
                            <Upload className="w-4 h-4 mr-1" />
                            上传PDF
                          </>
                        )}
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => multiFileInputRef.current?.click()}
                        disabled={uploading || batchStatus.isUploading}
                      >
                        <Files className="w-4 h-4 mr-1" />
                        批量上传
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => folderInputRef.current?.click()}
                        disabled={uploading || batchStatus.isUploading}
                      >
                        <FolderOpen className="w-4 h-4 mr-1" />
                        文件夹导入
                      </Button>
                    </div>
                  </div>

                  {uploading && uploadProgress > 0 && (
                    <div className="mb-4 p-3 border rounded-lg">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-sm">{uploadStatus}</span>
                        <span className="text-sm text-muted-foreground">{uploadProgress}%</span>
                      </div>
                      <Progress value={uploadProgress} className="h-2" />
                    </div>
                  )}

                  {/* 批量上传进度显示 */}
                  {batchStatus.isUploading && (
                    <div className="mb-4 p-4 border rounded-lg bg-blue-50 dark:bg-blue-950/20">
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <Loader2 className="w-4 h-4 animate-spin text-blue-500" />
                          <span className="font-medium text-blue-700 dark:text-blue-300">
                            批量上传进行中
                          </span>
                        </div>
                        <span className="text-sm text-gray-600 dark:text-gray-400">
                          {batchStatus.completed + batchStatus.failed} / {batchStatus.total}
                        </span>
                      </div>

                      {/* 整体进度条 */}
                      <div className="mb-3">
                        <div className="h-2 bg-gray-200 dark:bg-gray-700 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-blue-500 transition-all duration-300"
                            style={{
                              width: `${((batchStatus.completed + batchStatus.failed) / batchStatus.total) * 100}%`
                            }}
                          />
                        </div>
                        <div className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                          成功: {batchStatus.completed} | 失败: {batchStatus.failed}
                        </div>
                      </div>

                      {/* 当前文件进度 */}
                      {batchStatus.current && (
                        <div className="mt-3 p-2 bg-white dark:bg-gray-800 rounded border">
                          <div className="text-sm mb-1 truncate">
                            正在处理: <span className="font-medium">{batchStatus.current}</span>
                          </div>
                          <div className="h-1.5 bg-gray-200 dark:bg-gray-700 rounded-full overflow-hidden">
                            <div
                              className="h-full bg-green-500 transition-all duration-300"
                              style={{ width: `${batchStatus.currentProgress}%` }}
                            />
                          </div>
                          <div className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                            {batchStatus.currentProgress}%
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {/* 批量上传完成后的错误列表 */}
                  {!batchStatus.isUploading && batchStatus.errors.length > 0 && (
                    <div className="mb-4 p-3 border border-red-300 rounded-lg bg-red-50 dark:bg-red-950/20">
                      <div className="font-medium text-red-700 dark:text-red-300 mb-2">
                        以下文件上传失败：
                      </div>
                      <ul className="text-sm space-y-1 max-h-40 overflow-y-auto">
                        {batchStatus.errors.map((error, idx) => (
                          <li key={idx} className="text-red-600 dark:text-red-400">
                            • {error}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <ScrollArea className="flex-1">
                    {documents.length === 0 ? (
                      <div className="text-center py-12 text-muted-foreground text-sm">
                        <FileText className="w-12 h-12 mx-auto mb-2 opacity-50" />
                        <p>暂无文档</p>
                        <p className="text-xs mt-1">上传PDF文档到此知识库</p>
                      </div>
                    ) : (
                      <div className="space-y-2">
                        {documents.map((doc) => (
                          <div
                            key={doc.doc_id}
                            className="p-3 rounded-lg border hover:bg-accent transition-all"
                          >
                            <div className="flex items-start justify-between">
                              <div className="flex-1 min-w-0">
                                <div className="flex items-center gap-2">
                                  <FileText className="w-4 h-4 text-blue-500" />
                                  <h4 className="font-medium truncate">{doc.filename}</h4>
                                </div>
                                <div className="flex items-center gap-3 mt-2 text-xs text-muted-foreground">
                                  <span>文档块: {doc.chunk_count}</span>
                                  <span>上传: {new Date(doc.upload_time).toLocaleString('zh-CN')}</span>
                                </div>
                              </div>
                              <Button
                                size="sm"
                                variant="ghost"
                                className="h-8 w-8 p-0 ml-2"
                                onClick={() => handleDeleteDocument(doc.doc_id)}
                              >
                                <Trash2 className="w-4 h-4 text-destructive" />
                              </Button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </ScrollArea>
                </>
              ) : (
                <div className="flex-1 flex items-center justify-center text-muted-foreground text-sm">
                  <div className="text-center">
                    <Database className="w-16 h-16 mx-auto mb-4 opacity-30" />
                    <p>请选择一个知识库</p>
                    <p className="text-xs mt-1">查看和管理知识库中的文档</p>
                  </div>
                </div>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* 创建知识库对话框 */}
      <Dialog open={createDialogOpen} onOpenChange={setCreateDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>创建新知识库</DialogTitle>
            <DialogDescription>
              输入知识库的基本信息
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4 py-4">
            <div className="space-y-2">
              <Label htmlFor="kb-id">知识库 ID *</Label>
              <Input
                id="kb-id"
                placeholder="例如：tech_docs"
                value={newKBID}
                onChange={(e) => setNewKBID(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                唯一标识符，只能包含字母、数字和下划线
              </p>
            </div>

            <div className="space-y-2">
              <Label htmlFor="kb-name">知识库名称 *</Label>
              <Input
                id="kb-name"
                placeholder="例如：技术文档库"
                value={newKBName}
                onChange={(e) => setNewKBName(e.target.value)}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="kb-desc">描述（可选）</Label>
              <Textarea
                id="kb-desc"
                placeholder="简要描述这个知识库的用途"
                value={newKBDesc}
                onChange={(e) => setNewKBDesc(e.target.value)}
                rows={3}
              />
            </div>
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateDialogOpen(false)}>
              取消
            </Button>
            <Button onClick={handleCreateKB} disabled={loading || !newKBName.trim() || !newKBID.trim()}>
              {loading ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  创建中...
                </>
              ) : (
                '创建'
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* 向量化预览对话框 */}
      <Dialog open={vectorPreviewOpen} onOpenChange={setVectorPreviewOpen}>
        <DialogContent className="max-w-4xl h-[80vh]">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Database className="w-5 h-5" />
              向量化预览 - {vectorPreview?.kb_name}
            </DialogTitle>
            <DialogDescription>
              嵌入模型: {vectorPreview?.embedding_model} | 总文档块: {vectorPreview?.total_chunks} |
              显示: {vectorPreview?.preview_count}/{vectorPreview?.total_chunks}
            </DialogDescription>
          </DialogHeader>

          <ScrollArea className="flex-1 pr-4">
            {vectorPreview?.preview_chunks && vectorPreview.preview_chunks.length > 0 ? (
              <div className="space-y-4">
                {vectorPreview.preview_chunks.map((chunk: any, idx: number) => (
                  <div key={chunk.chunk_id} className="p-4 border rounded-lg bg-muted/30">
                    <div className="flex items-start justify-between mb-2">
                      <Badge variant="outline" className="font-mono text-xs">
                        #{idx + 1} - {chunk.chunk_id.substring(0, 12)}...
                      </Badge>
                      <div className="text-xs text-muted-foreground">
                        {chunk.content_length} 字符 | {chunk.vector_dimension} 维向量
                      </div>
                    </div>

                    <div className="mb-3">
                      <p className="text-sm font-medium mb-1">文本内容:</p>
                      <p className="text-sm text-muted-foreground bg-background p-2 rounded border">
                        {chunk.content}
                      </p>
                    </div>

                    <div className="mb-3">
                      <p className="text-sm font-medium mb-1">元数据:</p>
                      <div className="text-xs font-mono bg-background p-2 rounded border">
                        <div className="grid grid-cols-2 gap-2">
                          {chunk.metadata.source && (
                            <div><span className="text-muted-foreground">来源:</span> {chunk.metadata.source}</div>
                          )}
                          {chunk.metadata.page_number && (
                            <div><span className="text-muted-foreground">页码:</span> {chunk.metadata.page_number}</div>
                          )}
                          {chunk.metadata.doc_id && (
                            <div><span className="text-muted-foreground">文档ID:</span> {chunk.metadata.doc_id.substring(0, 16)}...</div>
                          )}
                          {chunk.metadata.chunk_id !== undefined && (
                            <div><span className="text-muted-foreground">块ID:</span> {chunk.metadata.chunk_id}</div>
                          )}
                        </div>
                      </div>
                    </div>

                    {chunk.vector_preview && (
                      <div>
                        <p className="text-sm font-medium mb-1">向量预览（前5维）:</p>
                        <div className="text-xs font-mono bg-background p-2 rounded border">
                          [{chunk.vector_preview.map((v: number) => v.toFixed(6)).join(', ')}...]
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-center py-12 text-muted-foreground">
                <Database className="w-12 h-12 mx-auto mb-2 opacity-50" />
                <p>暂无向量数据</p>
              </div>
            )}
          </ScrollArea>

          <DialogFooter>
            <Button variant="outline" onClick={() => setVectorPreviewOpen(false)}>
              关闭
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}