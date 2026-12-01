import * as echarts from 'echarts/core'
import { BarChart, HeatmapChart, LineChart, PieChart, ScatterChart } from 'echarts/charts'
import {
  AriaComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  BarChart,
  HeatmapChart,
  LineChart,
  PieChart,
  ScatterChart,
  AriaComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
])

/** 答题纸图表主题：墨色文字、纸色细线；数据系列颜色仍由各图按科目／分档指定。 */
export const PAPER_THEME = 'kaoyan-paper'
const ink2 = '#5c574e'
const rule = '#d8d1c2'
const faintRule = '#ece7dc'
const axis = {
  axisLine: { lineStyle: { color: rule } },
  axisTick: { lineStyle: { color: rule } },
  axisLabel: { color: ink2 },
  nameTextStyle: { color: ink2 },
  splitLine: { lineStyle: { color: faintRule } },
}
echarts.registerTheme(PAPER_THEME, {
  color: ['#2f4a7a', '#6b5a8a', '#9a7b3c', '#4f7d8c', '#4a463f', '#2e6b4f'],
  backgroundColor: 'transparent',
  textStyle: { color: '#23211d', fontFamily: '-apple-system, "PingFang SC", "Microsoft YaHei", sans-serif' },
  categoryAxis: axis,
  valueAxis: axis,
  legend: { textStyle: { color: ink2 } },
  tooltip: { backgroundColor: '#fbf9f4', borderColor: rule, textStyle: { color: '#23211d' } },
})

export type { EChartsOption } from 'echarts'
export type EChartsInstance = ReturnType<typeof echarts.init>
export default echarts
