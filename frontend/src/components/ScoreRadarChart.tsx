// The ESM build: the CommonJS lib/core default import is an object under Vite's dev pre-bundling.
import ReactEChartsCore from 'echarts-for-react/esm/core'
import { RadarChart } from 'echarts/charts'
import { RadarComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import type { ResumeDimension } from '../types/resume'

// Register only what the radar chart needs instead of the whole ECharts bundle.
echarts.use([RadarChart, RadarComponent, CanvasRenderer])

function formatRadarLabel(name: string) {
  if (name.length <= 6) return name
  return name.match(/.{1,4}/g)?.join('\n') ?? name
}

/** Radar chart of resume dimension scores. Default export so it can be lazy-loaded. */
export default function ScoreRadarChart({ dimensions }: { dimensions: ResumeDimension[] }) {
  const option = {
    radar: {
      indicator: dimensions.map((dimension) => ({ name: formatRadarLabel(dimension.name), max: 100 })),
      shape: 'polygon',
      splitNumber: 4,
      axisName: {
        color: '#64748b',
        fontSize: 12,
        lineHeight: 16,
        width: 72,
        overflow: 'break',
      },
      radius: '58%',
      center: ['50%', '54%'],
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            value: dimensions.map((dimension) => dimension.score),
            name: '得分',
            areaStyle: { color: 'rgba(99, 102, 241, 0.2)' },
            lineStyle: { color: '#6366f1' },
            itemStyle: { color: '#6366f1' },
          },
        ],
      },
    ],
  }

  return <ReactEChartsCore echarts={echarts} option={option} style={{ height: '100%', width: '100%' }} />
}
