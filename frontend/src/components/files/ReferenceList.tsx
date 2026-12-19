import { FileTextOutlined } from '@ant-design/icons'
import { Empty, Tooltip } from 'antd'
import type { AssetBrief } from '../../types'

function textSize(value?: number): string {
  if (!value) return '已保存'
  return value > 10000 ? `${(value / 10000).toFixed(1)} 万字` : `${value} 字`
}

function referenceMeta(item: AssetBrief): string {
  const parts = [textSize(item.text_chars)]
  if (item.page_count) parts.push(`${item.page_count} 页`)
  if (item.source_complete === false) parts.push('部分页面需要 OCR')
  return parts.join(' · ')
}

export default function ReferenceList({ assets }: { assets: AssetBrief[] }) {
  const references = assets.filter(item => item.kind === 'reference')
  if (references.length === 0) {
    return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="尚未添加参考资料" />
  }
  return (
    <ul className="editor-reference-list">
      {references.map(item => (
        <li key={item.asset_id}>
          <FileTextOutlined />
          <Tooltip title={item.name}><b>{item.name}</b></Tooltip>
          <small>{referenceMeta(item)}</small>
        </li>
      ))}
    </ul>
  )
}
