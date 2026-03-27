// 聊天API适配器
export interface ImageReference {
  reference_id: number;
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

export interface ChatMessage {
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp?: string;
  references?: Array<{
    id: string;
    title: string;
    content: string;
    source: string;
  }>;
  imageReferences?: ImageReference[];  // 添加图片引用列表
}

export interface StreamingResponse {
  type: 'content_delta' | 'message_complete' | 'error' | 'image_reference' | 'cross_file_remark' | 'cross_file_hint';
  content?: string;
  full_content?: string;
  error?: string;
  timestamp: string;
  references?: Array<any>;
  // 图片引用相关字段
  image_id?: string;
  referenced_by?: number[];
  reference_id?: number;
  page_number?: number;
  image_index?: number;
  base64_data?: string;
  width?: number;
  height?: number;
  image_type?: string;
  source_info?: string;
  // 跨文件引用备注字段
  remarks?: Array<{
    reference_text: string;
    source_file: string;
    contents: Array<{
      page: number;
      content: string;
    }>;
  }>;
  // 跨文件检索提示字段
  message?: string;
  files?: string[];
  original_files?: string[];  // 原始检索的文件名
}

// 内容块接口（支持多模态）
export interface ContentBlock {
  type: 'text' | 'image' | 'audio' | 'pdf';
  content: string;
  thumbnail?: string;
  transcription?: string; // 音频转写文本
  filename?: string; // PDF文件名
  filesize?: number; // PDF文件大小
}

// 向量化预览接口
export interface VectorChunkPreview {
  chunk_id: string;
  content: string;
  content_length: number;
  metadata: Record<string, any>;
  vector_preview: number[] | null;
  vector_dimension: number;
}

export interface VectorPreviewResponse {
  success: boolean;
  kb_id: string;
  kb_name: string;
  total_chunks: number;
  preview_count: number;
  embedding_model: string;
  preview_chunks: VectorChunkPreview[];
}

export interface ChatRequest {
  content: string;
  content_blocks?: ContentBlock[];
  pdf_chunks?: any[];  // PDF文档块信息，用于引用溯源
  history: Array<{
    role: string;
    content: string;
    content_blocks?: ContentBlock[];
  }>;
  model?: string;
  knowledge_base?: string;
}

 /** 已修改远程端口为8030
   */
const API_BASE_URL = 'http://localhost:8030';

export class ChatAPI {
  private baseUrl: string;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  /**
   * 流式聊天接口
   */
  async *streamChat(request: ChatRequest): AsyncGenerator<StreamingResponse, void, unknown> {
    try {
      console.log('🌐 发起API请求到:', `${this.baseUrl}/api/chat/stream`);
      console.log('📤 请求数据:', {
        content: request.content,
        content_blocks_count: request.content_blocks?.length || 0,
        audio_blocks: request.content_blocks?.filter(b => b.type === 'audio').length || 0,
        has_transcription: request.content_blocks?.some(b => b.type === 'audio' && b.transcription) || false,
        pdf_chunks_count: request.pdf_chunks?.length || 0,
        history_count: request.history?.length || 0,
        model: request.model
      });
      
      // 调试PDF chunks
      if (request.pdf_chunks && request.pdf_chunks.length > 0) {
        console.log('📚 前端发送PDF chunks数量:', request.pdf_chunks.length);
        console.log('📚 前端PDF chunks预览:', request.pdf_chunks.slice(0, 2));
      } else {
        console.log('📚 前端没有PDF chunks数据');
      }

      // 详细显示content_blocks
      if (request.content_blocks && request.content_blocks.length > 0) {
        console.log('📋 详细content_blocks:', request.content_blocks.map(b => ({
          type: b.type,
          hasContent: !!b.content,
          hasTranscription: !!b.transcription,
          transcriptionPreview: b.transcription ? b.transcription.substring(0, 50) + '...' : 'N/A'
        })));
      }
      
      const response = await fetch(`${this.baseUrl}/api/chat/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
        },
        body: JSON.stringify({
          content: request.content,
          content_blocks: request.content_blocks || [],
          pdf_chunks: request.pdf_chunks || [],
          history: request.history,
          model: request.model || 'gpt-4o',
          knowledge_base: request.knowledge_base || 'default'
        }),
      });

      console.log('📡 收到响应，状态码:', response.status);
      
      if (!response.ok) {
        const errorText = await response.text();
        console.error('❌ HTTP错误:', response.status, errorText);
        throw new Error(`HTTP error! status: ${response.status}, body: ${errorText}`);
      }

      const reader = response.body?.getReader();
      if (!reader) {
        console.error('❌ 无法获取响应流读取器');
        throw new Error('无法读取响应流');
      }
      
      console.log('📖 开始读取流式响应...');

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        
        if (done) {
          console.log('✅ 流式响应读取完成');
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        console.log('📋 收到数据块，缓冲区长度:', buffer.length);
        
        // 处理 Server-Sent Events 格式
        const lines = buffer.split('\n');
        buffer = lines.pop() || ''; // 保留最后一行（可能不完整）

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const data = JSON.parse(line.slice(6));
              console.log('✨ 解析SSE数据:', data.type, data.content?.substring(0, 30));
              yield data as StreamingResponse;

              // 如果收到完成或错误信号，停止解析（image_reference不中断流）
              if (data.type === 'message_complete' || data.type === 'error') {
                console.log('🏁 收到完成或错误信号，结束流');
                return;
              }
            } catch (e) {
              console.warn('⚠️ 解析SSE数据失败:', e, '原始行:', line);
            }
          }
        }
      }
    } catch (error) {
      console.error('流式聊天请求失败:', error);
      yield {
        type: 'error',
        error: error instanceof Error ? error.message : '未知错误',
        timestamp: new Date().toISOString()
      };
    }
  }

  /**
   * 同步聊天接口
   */
  async chat(request: ChatRequest): Promise<ChatMessage> {
    try {
      const response = await fetch(`${this.baseUrl}/api/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          content: request.content,
          content_blocks: request.content_blocks || [],
          pdf_chunks: request.pdf_chunks || [],
          history: request.history,
          model: request.model || 'gpt-4o',
          knowledge_base: request.knowledge_base || 'default'
        }),
      });

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const result = await response.json();
      return {
        role: result.role,
        content: result.content,
        timestamp: result.timestamp,
        references: result.references
      };
    } catch (error) {
      console.error('同步聊天请求失败:', error);
      throw error;
    }
  }

  /**
   * 获取可用模型列表
   */
  async getModels(): Promise<Array<{id: string, name: string, description: string}>> {
    try {
      const response = await fetch(`${this.baseUrl}/api/models`);
      
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const result = await response.json();
      return result.models;
    } catch (error) {
      console.error('获取模型列表失败:', error);
      throw error;
    }
  }

  /**
   * 获取知识库列表
   */
  async getKnowledgeBases(): Promise<Array<{kb_id: string, kb_name: string, description: string}>> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-bases`);
      
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const result = await response.json();
      return result.knowledge_bases;
    } catch (error) {
      console.error('获取知识库列表失败:', error);
      throw error;
    }
  }

  /**
   * 健康检查
   */
  async health(): Promise<{status: string, version: string}> {
    try {
      const response = await fetch(`${this.baseUrl}/`);

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('健康检查失败:', error);
      throw error;
    }
  }

  /**
   * 创建知识库
   */
  async createKnowledgeBase(kb_id: string, kb_name: string, description: string = ''): Promise<{success: boolean, kb_id: string, message: string}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-base/create`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          kb_id,
          kb_name,
          description
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('创建知识库失败:', error);
      throw error;
    }
  }

  /**
   * 删除知识库
   */
  async deleteKnowledgeBase(kb_id: string): Promise<{success: boolean, message: string}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-base/${kb_id}`, {
        method: 'DELETE',
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('删除知识库失败:', error);
      throw error;
    }
  }

  /**
   * 上传文档到知识库（同步，适合小文件）
   */
  async uploadDocumentToKB(kb_id: string, fileData: string, filename: string): Promise<{success: boolean, doc_id?: string, filename?: string, chunk_count?: number}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-base/${kb_id}/upload`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          content: fileData,
          filename
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('上传文档失败:', error);
      throw error;
    }
  }

  /**
   * 异步上传文档到知识库（适合大文件）
   */
  async uploadDocumentToKBAsync(kb_id: string, fileData: string, filename: string): Promise<{success: boolean, task_id: string, status: string, message: string}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-base/${kb_id}/upload/async`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          content: fileData,
          filename
        }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('异步上传文档失败:', error);
      throw error;
    }
  }

  /**
   * 获取任务状态
   */
  async getTaskStatus(task_id: string): Promise<{task_id: string, status: string, progress: number, result?: any, error?: string}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/tasks/${task_id}`);

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('获取任务状态失败:', error);
      throw error;
    }
  }

  /**
   * 监听任务进度（SSE）
   */
  async *streamTaskProgress(task_id: string): AsyncGenerator<{type: string, progress?: number, status?: string, result?: any, error?: string}, void, unknown> {
    try {
      const response = await fetch(`${this.baseUrl}/api/tasks/${task_id}/stream`, {
        headers: {
          'Accept': 'text/event-stream',
        },
      });

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const reader = response.body?.getReader();
      if (!reader) {
        throw new Error('无法读取响应流');
      }

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();

        if (done) {
          break;
        }

        buffer += decoder.decode(value, { stream: true });

        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const data = JSON.parse(line.slice(6));
              yield data;

              if (data.type === 'completed' || data.type === 'error') {
                return;
              }
            } catch (e) {
              console.warn('解析SSE数据失败:', e);
            }
          }
        }
      }
    } catch (error) {
      console.error('监听任务进度失败:', error);
      throw error;
    }
  }

  /**
   * 获取知识库中的文档列表
   */
  async getDocuments(kb_id: string): Promise<{documents: Array<{doc_id: string, filename: string, upload_time: string, chunk_count: number}>}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-base/${kb_id}/documents`);

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('获取文档列表失败:', error);
      throw error;
    }
  }

  /**
   * 获取知识库向量化预览（调试用）
   */
  async getVectorPreview(kb_id: string, limit: number = 10): Promise<VectorPreviewResponse> {
    try {
      const url = `${this.baseUrl}/api/knowledge-base/${kb_id}/vectors/preview?limit=${limit}`;
      console.log('[向量预览] 发起请求到:', url);
      console.log('[向量预览] baseUrl:', this.baseUrl);
      console.log('[向量预览] kb_id:', kb_id);

      const response = await fetch(url);

      console.log('[向量预览] 响应状态:', response.status);

      if (!response.ok) {
        const errorText = await response.text();
        console.error('[向量预览] HTTP错误:', {
          status: response.status,
          statusText: response.statusText,
          body: errorText,
          url: url
        });

        // 区分不同的错误类型
        if (response.status === 404) {
          throw new Error(`后端服务未找到端点 (404)。请确保: 1) 后端已启动 2) URL正确: ${url}`);
        } else if (response.status === 500) {
          throw new Error(`后端服务错误 (500): ${errorText}`);
        }

        throw new Error(`HTTP error! status: ${response.status}, body: ${errorText}`);
      }

      const data = await response.json();
      console.log('[向量预览] 成功获取数据', {
        total_chunks: data.total_chunks,
        preview_count: data.preview_count
      });

      return data;
    } catch (error) {
      const errorMsg = error instanceof Error ? error.message : '获取向量预览失败';
      console.error('[向量预览] 完整错误信息:', {
        error: errorMsg,
        errorType: error instanceof Error ? error.constructor.name : typeof error,
        baseUrl: this.baseUrl
      });
      throw new Error(errorMsg);
    }
  }

  /**
   * 删除知识库中的文档
   */
  async deleteDocument(kb_id: string, doc_id: string): Promise<{success: boolean, message: string}> {
    try {
      const response = await fetch(`${this.baseUrl}/api/knowledge-base/${kb_id}/document/${doc_id}`, {
        method: 'DELETE',
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('删除文档失败:', error);
      throw error;
    }
  }
}

// 创建默认实例
export const chatAPI = new ChatAPI(); 