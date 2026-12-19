import type { ThemeConfig } from 'antd'

export const enterpriseTheme: ThemeConfig = {
  token: {
    colorPrimary: '#007aff',
    colorInfo: '#007aff',
    colorSuccess: '#34c759',
    colorWarning: '#ff9f0a',
    colorError: '#ff3b30',
    colorText: '#1d1d1f',
    colorTextSecondary: '#6e6e73',
    colorBgLayout: '#f5f5f7',
    colorBgContainer: '#ffffff',
    colorBorderSecondary: '#e5e5ea',
    borderRadius: 10,
    borderRadiusLG: 14,
    fontFamily: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "PingFang SC", "Microsoft YaHei UI", sans-serif',
  },
  components: {
    Layout: { headerBg: '#ffffff', siderBg: '#f5f5f7', bodyBg: '#f5f5f7' },
    Menu: {
      darkItemBg: '#1d1d1f', darkItemSelectedBg: '#007aff', darkItemHoverBg: '#2c2c2e',
    },
    Button: { controlHeight: 36, borderRadius: 10 },
    Card: { headerBg: '#ffffff' },
    Input: { activeBorderColor: '#007aff', hoverBorderColor: '#409cff' },
  },
}
