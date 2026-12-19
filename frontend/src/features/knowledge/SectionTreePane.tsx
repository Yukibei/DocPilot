import { Empty, Input, Tree } from 'antd'
import type { DataNode } from 'antd/es/tree'
import { useMemo, useState } from 'react'
import type { SectionNode } from './types'

interface Props {
  sections: SectionNode[]
  onSelect(path: string[]): void
}

interface Accumulator {
  count: number
  path: string[]
  children: Map<string, Accumulator>
}

function insert(root: Map<string, Accumulator>, node: SectionNode): void {
  let level = root
  const walked: string[] = []
  for (const name of node.section_path) {
    walked.push(name)
    let current = level.get(name)
    if (!current) {
      current = { count: 0, path: [...walked], children: new Map() }
      level.set(name, current)
    }
    current.count += node.chunk_count
    level = current.children
  }
}

function toTreeData(level: Map<string, Accumulator>): DataNode[] {
  return [...level.entries()].map(([name, node]) => ({
    key: node.path.join(' > '),
    title: `${name}（${node.count}）`,
    children: node.children.size ? toTreeData(node.children) : undefined,
  }))
}

export function SectionTreePane({ sections, onSelect }: Props) {
  const [keyword, setKeyword] = useState('')

  const treeData = useMemo(() => {
    const root = new Map<string, Accumulator>()
    const filtered = keyword.trim()
      ? sections.filter(item => item.section_path.some(part => part.includes(keyword.trim())))
      : sections
    filtered.forEach(item => insert(root, item))
    return toTreeData(root)
  }, [sections, keyword])

  return <div className="knowledge-tree-pane">
    <div className="knowledge-pane-head">
      <b>知识库结构</b>
      <span>{sections.length} 个章节路径</span>
    </div>
    <Input.Search
      allowClear
      placeholder="筛选章节"
      value={keyword}
      onChange={event => setKeyword(event.target.value)}
    />
    <div className="knowledge-tree-scroll">
      {treeData.length
        ? <Tree
            treeData={treeData}
            showLine
            onSelect={keys => {
              const key = keys[0]
              if (typeof key === 'string') onSelect(key.split(' > '))
            }}
          />
        : <Empty description="没有匹配的章节" image={Empty.PRESENTED_IMAGE_SIMPLE} />}
    </div>
  </div>
}
