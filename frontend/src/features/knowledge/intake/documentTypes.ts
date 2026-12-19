export type DocumentIntakeType =
  | 'standard'
  | 'historical_technical_bid'
  | 'construction_method'
  | 'hazardous_project'
  | 'cad_drawing'
  | 'image_document'

export interface DocumentTypeOption {
  key: DocumentIntakeType
  label: string
  shortLabel: string
  description: string
  pipeline: string
  accept: string
  available: boolean
}

export const DOCUMENT_TYPE_OPTIONS: DocumentTypeOption[] = [
  {
    key: 'standard',
    label: '标准文档',
    shortLabel: '标准',
    description: '规范、标准及条文类资料',
    pipeline: '清洗 → 规范编号 → 章节条款',
    accept: '.doc,.docx',
    available: true,
  },
  {
    key: 'historical_technical_bid',
    label: '历史技术标',
    shortLabel: '技术标',
    description: '历史投标文件和技术方案',
    pipeline: '清洗 → 章节 → 工程实体 → 入库',
    accept: '.doc,.docx',
    available: true,
  },
  {
    key: 'construction_method',
    label: '施工方案',
    shortLabel: '方案',
    description: '施工组织设计及专项方案',
    pipeline: '清洗 → 工法 → 资源配置 → 入库',
    accept: '.doc,.docx',
    available: true,
  },
  {
    key: 'hazardous_project',
    label: '危大工程文件',
    shortLabel: '危大',
    description: '危大工程清单和专项资料',
    pipeline: '清洗 → 危大分类 → 规则标记',
    accept: '.doc,.docx',
    available: true,
  },
  {
    key: 'cad_drawing',
    label: 'CAD 图纸',
    shortLabel: 'CAD',
    description: 'DWG、DXF 图纸及版本资料',
    pipeline: 'DWG/DXF → DXF 转换 → 结构化结果',
    accept: '.dwg,.dxf',
    available: true,
  },
  {
    key: 'image_document',
    label: '携图片文档',
    shortLabel: '图文',
    description: '包含现场照片、示意图的 Word',
    pipeline: '正文解析 → 图片归档 → OCR 待复核',
    accept: '.doc,.docx,.png,.jpg,.jpeg,.webp,.tif,.tiff',
    available: true,
  },
]

export function findDocumentType(key: DocumentIntakeType | null): DocumentTypeOption | undefined {
  return DOCUMENT_TYPE_OPTIONS.find(option => option.key === key)
}
