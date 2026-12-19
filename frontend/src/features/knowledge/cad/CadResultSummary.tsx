import {
  CheckCircleOutlined,
  DownloadOutlined,
  FileExcelOutlined,
  FileOutlined,
  FileTextOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { Tooltip } from 'antd'
import { cadArtifactUrl, cadSourceUrl } from '../api'
import type { CadArtifactType, CadAsset, SteelCadReport } from './types'

interface Props {
  report: SteelCadReport
  asset: CadAsset
  spaceId: string
}

const ARTIFACT_LABEL: Record<CadArtifactType, string> = {
  structured_report: '结构化解析结果',
  member_inventory: '逻辑构件清单',
  member_annotations: '构件标注模板',
  axis_annotations: '轴网标注模板',
}

function artifactIcon(type: CadArtifactType) {
  if (type === 'structured_report') return <FileTextOutlined />
  return <FileExcelOutlined />
}

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

function fileFormat(contentType: string): string {
  if (contentType.includes('json')) return 'JSON'
  if (contentType.includes('csv')) return 'CSV'
  return 'DWG/DXF'
}

export function CadResultSummary({ report, asset, spaceId }: Props) {
  const unlabeledAxes = report.axes.filter(axis => !axis.label).length
  const unknownMembers = report.members.filter(member => member.member_type === 'unknown').length
  const lowConfidenceMembers = report.members.filter(member => member.confidence < 0.75).length
  const qualityItems = [
    { label: '条轴线缺少轴号', count: unlabeledAxes },
    { label: '个构件类型待识别', count: unknownMembers },
    { label: '个低置信度构件', count: lowConfidenceMembers },
    { label: '条解析器告警', count: report.warnings.length },
  ].filter(item => item.count > 0)

  const metrics = [
    { label: '图纸', value: report.source_file_count },
    { label: '构件', value: report.members.length },
    { label: '轴网组', value: report.axis_groups.length },
    { label: '尺寸', value: report.dimensions.length },
    { label: '焊缝', value: report.welds.length },
    { label: '材料', value: report.materials.length },
  ]

  return <section className="cad-result-summary">
    <header className="cad-result-header">
      <div>
        <h3>解析结果</h3>
        <p>{asset.document.original_filename}</p>
        <small>协议 {report.schema_version} · 解析器 {report.parser_version}</small>
      </div>
      <span className="cad-archive-status"><CheckCircleOutlined /> 已归档</span>
    </header>

    <dl className="cad-result-metrics">
      {metrics.map(metric => <div key={metric.label}>
        <dt>{metric.label}</dt>
        <dd>{metric.value}</dd>
      </div>)}
    </dl>

    <section className="cad-result-section">
      <header>
        <h4>质量提示</h4>
        <span>{qualityItems.length ? `${asset.run.review_required_count} 项待复核` : '未发现问题'}</span>
      </header>
      {qualityItems.length ? <>
        <ul className="cad-quality-summary">
          {qualityItems.map(item => <li key={item.label}>
            <WarningOutlined /> <b>{item.count}</b>{item.label}
          </li>)}
        </ul>
        {report.warnings.length ? <ul className="cad-parser-warnings">
          {report.warnings.map(warning => <li key={warning}>{warning}</li>)}
        </ul> : null}
      </> : <p className="cad-quality-passed"><CheckCircleOutlined /> 当前解析结果未发现需要复核的问题</p>}
    </section>

    <section className="cad-result-section">
      <header>
        <h4>解析产物</h4>
        <span>来源文件及分析版本 V{asset.run.version_number} 已存储</span>
      </header>
      <div className="cad-download-list">
        <div className="cad-download-row">
          <FileOutlined className="cad-file-icon" />
          <span><b>原始图纸</b><small>{asset.document.original_filename}</small></span>
          <code>{fileFormat(asset.document.content_type)}</code>
          <small>{formatBytes(asset.document.source_size_bytes)}</small>
          <Tooltip title="下载原始图纸">
            <a aria-label="下载原始图纸" href={cadSourceUrl(spaceId, asset.document.id)}><DownloadOutlined /></a>
          </Tooltip>
        </div>
        {asset.artifacts.map(artifact => <div className="cad-download-row" key={artifact.id}>
          <span className="cad-file-icon">{artifactIcon(artifact.artifact_type)}</span>
          <span><b>{ARTIFACT_LABEL[artifact.artifact_type]}</b><small>{artifact.filename}</small></span>
          <code>{fileFormat(artifact.content_type)}</code>
          <small>{formatBytes(artifact.size_bytes)}</small>
          <Tooltip title={`下载 ${artifact.filename}`}>
            <a aria-label={`下载 ${artifact.filename}`} href={cadArtifactUrl(spaceId, asset.document.id, asset.run.id, artifact.id)}><DownloadOutlined /></a>
          </Tooltip>
        </div>)}
      </div>
    </section>
  </section>
}
