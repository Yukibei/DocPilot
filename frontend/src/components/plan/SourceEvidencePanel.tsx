import { CheckCircleFilled, FileSearchOutlined, WarningFilled } from '@ant-design/icons'
import type { SourceEvidence } from '../../types'
import '../ai/ai.css'

const EVIDENCE_MODE: Record<string, string> = {
  extract: '原文摘录',
  faithful_summary: '忠实摘要',
  draft: '基于资料创作',
}

export function SourceEvidencePanel({ evidence }: { evidence: SourceEvidence[] }) {
  if (evidence.length === 0) return null

  return (
    <section className="ai-evidence" aria-label="来源证据">
      <header><FileSearchOutlined /><b>来源证据</b><span>{evidence.length} 项</span></header>
      <div className="ai-evidence-list">
        {evidence.map((item, index) => (
          <details key={`${item.asset_id}-${item.section_id}`} className="ai-evidence-item">
            <summary>
              <sup>[{index + 1}]</sup>
              <span>
                <b>{item.section_heading || item.asset_name || item.asset_id}</b>
                <small>{EVIDENCE_MODE[item.mode] || item.mode} · {item.asset_name || item.asset_id}</small>
              </span>
              {item.coverage_complete
                ? <CheckCircleFilled className="is-complete" title="已完整读取" />
                : <WarningFilled className="is-incomplete" title="读取不完整" />}
            </summary>
            <p>
              {item.start_page ? `PDF 第 ${item.start_page}-${item.end_page || item.start_page} 页。` : ''}
              {item.notes || (item.coverage_complete ? '该章节已完整读取，可回查来源。' : '该来源仍需人工核对完整性。')}
            </p>
          </details>
        ))}
      </div>
    </section>
  )
}
