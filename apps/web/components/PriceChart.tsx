"use client";

import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  CrosshairMode,
  type IChartApi,
  type ISeriesApi,
  type Time,
} from "lightweight-charts";

export type ChartBar = {
  time: string | number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

type Props = { bars: ChartBar[] };

export function PriceChart({ bars }: Props) {
  const host = useRef<HTMLDivElement | null>(null);
  const chart = useRef<IChartApi | null>(null);
  const candles = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volume = useRef<ISeriesApi<"Histogram"> | null>(null);

  useEffect(() => {
    if (!host.current) return;

    const instance = createChart(host.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#7d8fa3",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(30, 42, 54, 0.55)" },
        horzLines: { color: "rgba(30, 42, 54, 0.55)" },
      },
      rightPriceScale: { borderColor: "#1e2a36", scaleMargins: { top: 0.08, bottom: 0.26 } },
      timeScale: { borderColor: "#1e2a36", rightOffset: 4, barSpacing: 7, fixLeftEdge: true },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: "#2fd4c4", width: 1, style: 2, labelBackgroundColor: "#152430" },
        horzLine: { color: "#2fd4c4", width: 1, style: 2, labelBackgroundColor: "#152430" },
      },
    });

    candles.current = instance.addCandlestickSeries({
      priceLineVisible: true,
      lastValueVisible: true,
      upColor: "#3ddc97",
      downColor: "#ff5c6c",
      wickUpColor: "#3ddc97",
      wickDownColor: "#ff5c6c",
      borderVisible: false,
    });

    volume.current = instance.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "vol",
      priceLineVisible: false,
      lastValueVisible: false,
    });
    instance.priceScale("vol").applyOptions({ visible: false, scaleMargins: { top: 0.8, bottom: 0 } });

    chart.current = instance;

    return () => {
      instance.remove();
      chart.current = null;
      candles.current = null;
      volume.current = null;
    };
  }, []);

  useEffect(() => {
    if (!candles.current || !volume.current) return;
    candles.current.setData(
      bars.map((b) => ({
        time: b.time as Time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      })),
    );
    volume.current.setData(
      bars.map((b) => ({
        time: b.time as Time,
        value: b.volume,
        color: b.close >= b.open ? "rgba(61, 220, 151, 0.28)" : "rgba(255, 92, 108, 0.28)",
      })),
    );
    chart.current?.timeScale().fitContent();
  }, [bars]);

  return <div ref={host} className="chart-host" />;
}
