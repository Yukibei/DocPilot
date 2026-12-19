import { CheckOutlined, DownOutlined, LoadingOutlined } from '@ant-design/icons'
import { Dropdown } from 'antd'
import type { MenuProps } from 'antd'
import { useMemo } from 'react'
import { useSpace } from './SpaceProvider'
import type { SpaceKind } from './types'

const kindLabel: Record<SpaceKind, string> = {
  personal: '个人',
  department: '部门',
  project: '项目',
}

export function SpaceSwitcher() {
  const { spaces, currentSpace, loading, switchingSpaceId, switchSpace } = useSpace()
  const busy = loading || switchingSpaceId !== null
  const empty = !loading && spaces.length === 0

  const items = useMemo<MenuProps['items']>(() => {
    if (empty) {
      return [{ key: 'empty', disabled: true, label: '暂无可用空间' }]
    }
    return spaces.map(space => ({
      key: space.id,
      disabled: busy || space.id === switchingSpaceId,
      label: (
        <span className="space-menu-item">
          <span className="space-menu-main">
            <b>{space.name}</b>
            <small>{kindLabel[space.kind]}空间</small>
          </span>
          {currentSpace?.id === space.id ? <CheckOutlined className="space-menu-check" /> : null}
        </span>
      ),
    }))
  }, [busy, currentSpace?.id, empty, spaces, switchingSpaceId])

  const title = loading
    ? '加载空间…'
    : empty
      ? '未绑定空间'
      : currentSpace?.name ?? '选择空间'
  const kind = currentSpace ? kindLabel[currentSpace.kind] : null

  return (
    <Dropdown
      trigger={['click']}
      disabled={busy}
      placement="bottomRight"
      menu={{
        items,
        selectable: true,
        selectedKeys: currentSpace ? [currentSpace.id] : [],
        className: 'space-switcher-menu',
        onClick: ({ key }) => {
          if (key === 'empty') return
          void switchSpace(key)
        },
      }}
    >
      <button
        type="button"
        data-testid="space-switcher"
        className={`space-switcher-trigger${busy ? ' is-busy' : ''}${empty ? ' is-empty' : ''}`}
        aria-label="当前空间"
        aria-haspopup="menu"
        disabled={busy}
      >
        <span className="space-switcher-copy">
          <span className="space-switcher-kicker">当前空间</span>
          <span className="space-switcher-name" title={title}>{title}</span>
        </span>
        {kind ? <span className="space-switcher-badge">{kind}</span> : null}
        {busy
          ? <LoadingOutlined className="space-switcher-caret" spin />
          : <DownOutlined className="space-switcher-caret" />}
      </button>
    </Dropdown>
  )
}
