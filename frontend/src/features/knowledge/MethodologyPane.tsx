import {
  CheckCircleOutlined,
  DatabaseOutlined,
  SafetyCertificateOutlined,
  TagsOutlined,
} from '@ant-design/icons'
import { Tabs, Tag } from 'antd'
import { useEffect, useState } from 'react'
import { fetchMethodology } from './api'
import {
  REUSE_POLICY_LABEL,
  type KnowledgeStats,
  type Methodology,
  type TagBucket,
} from './types'

interface Props {
  stats: KnowledgeStats | null
  tags: TagBucket[]
  sectionPath: string[] | null
}

const POLICY_HINT: Record<string, string> = {
  adaptable_method: '施工方法与工艺，可直接迁移复用',
  quote_required: '规范与技术要求，引用时须保留原文',
  same_project_only: '原项目专属事实，换项目必须人工替换',
  resource_commitment: '人员设备等资源承诺，新项目需重新确认',
  credential_evidence: '资质与业绩证明，新项目需替换为对应材料',
  structure_only: '仅提供结构骨架，不含可引用事实',
}

function TagDistribution({ tags }: { tags: TagBucket[] }) {
  const merged = new Map<string, number>()
  tags.forEach(item => {
    merged.set(item.reuse_policy, (merged.get(item.reuse_policy) ?? 0) + item.chunk_count)
  })
  const buckets = [...merged.entries()].sort((left, right) => right[1] - left[1])
  const total = buckets.reduce((sum, [, count]) => sum + count, 0)

  return <div className="knowledge-tag-grid">
    {buckets.map(([policy, count]) => <article key={policy} className="knowledge-tag-card">
      <b>{count}</b>
      <span>{REUSE_POLICY_LABEL[policy] ?? policy}</span>
      <small>{POLICY_HINT[policy] ?? '未定义策略'}</small>
      <i style={{ width: total ? `${(count / total) * 100}%` : '0%' }} />
    </article>)}
  </div>
}

export function MethodologyPane({ stats, tags, sectionPath }: Props) {
  const [method, setMethod] = useState<Methodology | null>(null)

  useEffect(() => {
    let alive = true
    fetchMethodology()
      .then(value => { if (alive) setMethod(value) })
      .catch(() => undefined)
    return () => { alive = false }
  }, [])

  return <div className="knowledge-method">
    <header className="knowledge-method-head">
      <div>
        <span>钢结构投标知识库</span>
        <h2>{stats?.source_filename ?? '正在加载…'}</h2>
      </div>
      {stats ? <div className="knowledge-method-metrics">
        <div><b>{stats.chunk_count}</b><span>知识切片</span></div>
        <div><b>{stats.indexed_count}</b><span>向量索引</span></div>
        <div><b>{method?.downgraded_count ?? 0}</b><span>复核改判</span></div>
      </div> : null}
    </header>

    {sectionPath ? <p className="knowledge-current-section">
      当前章节：{sectionPath.join(' > ')}
    </p> : null}

    <Tabs
      defaultActiveKey="labeling"
      items={[
        {
          key: 'labeling',
          label: <span><TagsOutlined /> 标签如何标注</span>,
          children: <div className="knowledge-method-body">
            <h3>第一层 · 规则粗筛</h3>
            <p className="knowledge-method-note">
              按固定优先级自上而下匹配，命中即停。规则完全确定性，同一段文字任何时候都得到同一标签，可审计、可复现。
            </p>
            <ol className="knowledge-rule-list">
              {(method?.label_rules ?? []).map(rule => <li key={rule.order}>
                <span className="knowledge-rule-cond">{rule.condition}</span>
                <Tag color={rule.policy === 'same_project_only' ? 'red' : 'blue'}>
                  {rule.policy_label}
                </Tag>
              </li>)}
            </ol>

            <h3>第二层 · 模型复核</h3>
            <p className="knowledge-method-note">
              风险是非对称的：把旧项目事实误判成「可复用」，会让项目名、奖项、单位被抄进新标书；
              反过来误判只是少用一条证据。因此复核<b>只针对判为可复用的切片</b>，判断从严。
              本次复核 <b>{method?.reviewed_count ?? 0}</b> 条，改判 <b>{method?.downgraded_count ?? 0}</b> 条。
            </p>

            <h3>标注效果演进</h3>
            <table className="knowledge-evolution">
              <thead>
                <tr><th>阶段</th><th>旧项目专属</th><th>需原文引用</th><th>可迁移方法</th></tr>
              </thead>
              <tbody>
                {(method?.evolution ?? []).map(item => <tr key={item.stage}>
                  <td>
                    <b>{item.stage}</b>
                    <small>{item.detail}</small>
                  </td>
                  <td className="is-key">{item.same_project_only}</td>
                  <td>{item.quote_required}</td>
                  <td>{item.adaptable_method}</td>
                </tr>)}
              </tbody>
            </table>
            <p className="knowledge-method-note">
              旧项目专属事实从 144 条识别到 278 条——多出的 134 条，原本会被当作「可直接复用」写进新项目标书。
            </p>

            <h3>模型抓到的规则漏网之鱼</h3>
            <ul className="knowledge-case-list">
              {(method?.downgraded_cases ?? []).map(item => <li key={item.chunk_id}>
                <code>{item.chunk_id}</code>
                <span>{item.reason}</span>
              </li>)}
            </ul>
            <p className="knowledge-method-note">
              「中建科工」「优质结构奖」「上海建设工程档案馆」「1#楼」——这些词不在任何正则里，规则永远抓不到。
            </p>
          </div>,
        },
        {
          key: 'pipeline',
          label: <span><DatabaseOutlined /> 知识库如何构建</span>,
          children: <div className="knowledge-method-body">
            <ol className="knowledge-pipeline">
              {(method?.pipeline ?? []).map((stage, index) => <li key={stage.name}>
                <i>{index + 1}</i>
                <div>
                  <b>{stage.name}</b>
                  {stage.metric ? <em>{stage.metric}</em> : null}
                  <p>{stage.detail}</p>
                </div>
              </li>)}
            </ol>
            <p className="knowledge-method-note">
              全流程由脚本驱动、可重复执行。PostgreSQL 保存原文与定位、是唯一事实源；
              Qdrant 只存向量与过滤字段，可随时按事实源重建。
            </p>
          </div>,
        },
        {
          key: 'guardrails',
          label: <span><SafetyCertificateOutlined /> 生成为何可靠</span>,
          children: <div className="knowledge-method-body">
            <div className="knowledge-guard-grid">
              {(method?.guardrails ?? []).map(rail => <article key={rail.name}>
                <b><CheckCircleOutlined /> {rail.name}</b>
                <p>{rail.mechanism}</p>
                <small>执行方式：{rail.enforced_by}</small>
              </article>)}
            </div>
            <p className="knowledge-method-note">
              关键在于：模型负责组织语言，<b>裁决权始终在代码手里</b>。
              生成文本中的每个数字都会被回查所引证据原文，核验不通过的产出会被改名为「拦截稿」。
            </p>
          </div>,
        },
        {
          key: 'distribution',
          label: <span><TagsOutlined /> 标签分布</span>,
          children: <div className="knowledge-method-body">
            <TagDistribution tags={tags} />
            <p className="knowledge-method-note">
              面向新项目投标时，只有「可迁移方法」与「需原文引用」两类可以直接落进新文档，
              其余在生成环节会被拦截并要求人工替换。
            </p>
          </div>,
        },
      ]}
    />
  </div>
}
