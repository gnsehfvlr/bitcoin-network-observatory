'use client';

import { useEffect, useRef } from 'react';
import type { EChartsOption } from 'echarts';

export default function Chart({ option, height = 280 }: { option: EChartsOption; height?: number }) {
  const holder = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!holder.current) return;
    let active = true;
    let observer: ResizeObserver | undefined;
    let dispose = () => {};
    import('echarts').then((echarts) => {
      if (!active || !holder.current) return;
      const chart = echarts.init(holder.current, undefined, { renderer: 'canvas' });
      chart.setOption(option);
      observer = new ResizeObserver(() => chart.resize());
      observer.observe(holder.current);
      dispose = () => chart.dispose();
    });
    return () => { active = false; observer?.disconnect(); dispose(); };
  }, [option]);
  return <div ref={holder} role="img" aria-label="Interactive data chart" style={{ width: '100%', height }} />;
}
