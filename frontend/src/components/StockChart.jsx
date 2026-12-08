import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { finiteNumber, formatPrice, getJson } from '../api.js';

const PERIODS = ['1d', '1w', '1m', '3m', '6m', 'ytd', '1y', '3y', '5y', 'max'];
const PERIOD_LABELS = {
  '1d': '1D',
  '1w': '1W',
  '1m': '1M',
  '3m': '3M',
  '6m': '6M',
  ytd: 'YTD',
  '1y': '1Y',
  '3y': '3Y',
  '5y': '5Y',
  max: 'Max',
};
const MOVING_AVERAGES = [50, 100, 200];
const EMPTY_SOURCES = [];

function calculateReturn(rows, period) {
  const valid = rows.filter((row) => finiteNumber(row.Close) !== null);
  if (valid.length < 2) return null;
  const start = Number(valid[0].Close);
  const end = Number(valid[valid.length - 1].Close);
  if (start <= 0) return null;

  if (['1y', '3y', '5y', 'max'].includes(period)) {
    const elapsedYears = (
      new Date(valid[valid.length - 1].Date).getTime() - new Date(valid[0].Date).getTime()
    ) / (365.25 * 24 * 60 * 60 * 1000);
    if (elapsedYears <= 0) return null;
    return (Math.pow(end / start, 1 / elapsedYears) - 1) * 100;
  }
  return ((end / start) - 1) * 100;
}

function displayDate(value, period) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return period === '1d'
    ? date.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
    : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: '2-digit' });
}

function ChartTooltip({ active, payload, label, chartType, period }) {
  if (!active || !payload?.length) return null;
  const value = payload[0]?.value;
  return (
    <div className="chart-tooltip">
      <span>{displayDate(label, period)}</span>
      <strong>{chartType === 'price' ? formatPrice(value) : Number(value || 0).toLocaleString('en-IN')}</strong>
      <small>{chartType === 'price' ? 'Closing price' : 'Traded volume'}</small>
    </div>
  );
}

export default function StockChart({
  symbol,
  exchange,
  initialData = [],
  theme,
  onPeriodChange,
  initialDataStatus = 'unknown',
  initialDataMessage = '',
  initialDataSources = EMPTY_SOURCES,
}) {
  const [period, setPeriod] = useState('1y');
  const [chartType, setChartType] = useState('price');
  const [chartData, setChartData] = useState(initialData);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [movingAverages, setMovingAverages] = useState({});
  const [chartStatus, setChartStatus] = useState(initialDataStatus);
  const [chartStatusMessage, setChartStatusMessage] = useState(initialDataMessage);
  const [chartSources, setChartSources] = useState(initialDataSources);
  const chartRequest = useRef(null);
  const color = theme === 'dark' ? '#60a5fa' : '#2563eb';
  const chartReturn = useMemo(() => calculateReturn(chartData, period), [chartData, period]);
  const isPositive = chartReturn == null || chartReturn >= 0;
  const chartRows = useMemo(() => chartData.map((row, index, rows) => {
    const result = { ...row };
    MOVING_AVERAGES.forEach((windowSize) => {
      if (index + 1 < windowSize) {
        result[`MA${windowSize}`] = null;
        return;
      }
      const closes = rows.slice(index - windowSize + 1, index + 1)
        .map((item) => finiteNumber(item.Close))
        .filter((value) => value !== null);
      result[`MA${windowSize}`] = closes.length === windowSize
        ? closes.reduce((total, value) => total + value, 0) / windowSize
        : null;
    });
    return result;
  }), [chartData]);

  useEffect(() => {
    setChartData(initialData);
    setChartStatus(initialDataStatus);
    setChartStatusMessage(initialDataMessage);
    setChartSources(initialDataSources);
  }, [initialData, initialDataMessage, initialDataSources, initialDataStatus]);

  useEffect(() => () => chartRequest.current?.abort(), []);

  async function selectPeriod(nextPeriod) {
    chartRequest.current?.abort();
    const controller = new AbortController();
    chartRequest.current = controller;
    setPeriod(nextPeriod);
    onPeriodChange?.(nextPeriod);
    setLoading(true);
    setError('');
    try {
      const data = await getJson('/chart_data', {
        params: { symbol, period: nextPeriod, exchange },
        signal: controller.signal,
      });
      setChartData(Array.isArray(data.hist_json) ? data.hist_json : []);
      setChartStatus(data.data_status || 'unknown');
      setChartStatusMessage(data.data_status_message || '');
      setChartSources(Array.isArray(data.data_sources) ? data.data_sources : []);
    } catch (requestError) {
      if (requestError.name !== 'AbortError') {
        setError(requestError.message || 'Unable to load chart data.');
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  const data = chartRows.filter((row) => row && row.Date);

  return (
    <section className="panel chart-panel" aria-labelledby="chart-title">
      <div className="panel-heading chart-heading">
        <div>
          <span className="eyebrow">Price history</span>
          <h2 id="chart-title">Price trend</h2>
          <p>Explore historical closing prices and traded volume.</p>
        </div>
        <div className={`return-chip ${isPositive ? 'positive' : 'negative'}`} aria-live="polite">
          <span>{['1y', '3y', '5y'].includes(period) ? 'CAGR return' : 'Absolute return'}</span>
          <strong>{chartReturn == null ? 'N/A' : `${chartReturn >= 0 ? '+' : ''}${chartReturn.toFixed(1)}%`}</strong>
        </div>
      </div>
      {chartType === 'price' && period !== '1d' && (
        <div className="moving-average-controls" role="group" aria-label="Moving average indicators">
          <span>Moving averages</span>
          {MOVING_AVERAGES.map((windowSize) => (
            <label key={windowSize}>
              <input
                type="checkbox"
                checked={Boolean(movingAverages[windowSize])}
                onChange={(event) => setMovingAverages((current) => ({
                  ...current,
                  [windowSize]: event.target.checked,
                }))}
              />
              {windowSize}D
            </label>
          ))}
        </div>
      )}
      {['partial', 'stale', 'unavailable'].includes(chartStatus) && (
        <div className="chart-data-status" role="status">
          {chartStatusMessage || `Chart data is ${chartStatus}.`}
          {chartSources.length > 0 && <span> Source: {chartSources.join(', ')}.</span>}
        </div>
      )}

      <div className="chart-controls">
        <div className="segmented-control period-control" role="group" aria-label="Chart time period">
          {PERIODS.map((item) => (
            <button
              type="button"
              key={item}
              className={period === item ? 'active' : ''}
              aria-pressed={period === item}
              onClick={() => selectPeriod(item)}
            >
              {PERIOD_LABELS[item]}
            </button>
          ))}
        </div>
        <div className="segmented-control chart-type-control" role="group" aria-label="Chart data type">
          {['price', 'volume'].map((item) => (
            <button
              type="button"
              key={item}
              className={chartType === item ? 'active' : ''}
              aria-pressed={chartType === item}
              onClick={() => setChartType(item)}
            >
              {item === 'price' ? 'Price' : 'Volume'}
            </button>
          ))}
        </div>
      </div>

      <div className="chart-frame" aria-busy={loading}>
        {loading && <div className="chart-loading"><span className="spinner" /> Loading {period} chart…</div>}
        {error && <div className="chart-error" role="alert">{error}</div>}
        {!loading && !error && !data.length ? (
          <div className="chart-empty">No historical data is available for this period.</div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            {chartType === 'price' ? (
              <AreaChart data={data} margin={{ top: 16, right: 12, bottom: 4, left: 4 }}>
                <defs>
                  <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={color} stopOpacity={0.28} />
                    <stop offset="95%" stopColor={color} stopOpacity={0.01} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                <XAxis
                  dataKey="Date"
                  tickFormatter={(value) => displayDate(value, period)}
                  minTickGap={34}
                  tick={{ fill: 'var(--muted)', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  domain={['auto', 'auto']}
                  width={72}
                  tickFormatter={(value) => formatPrice(value, 0)}
                  tick={{ fill: 'var(--muted)', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip content={<ChartTooltip chartType={chartType} period={period} />} />
                <Area
                  type="monotone"
                  dataKey="Close"
                  stroke={color}
                  strokeWidth={2.5}
                  fill="url(#priceFill)"
                  connectNulls
                  isAnimationActive={false}
                  activeDot={{ r: 4, strokeWidth: 0 }}
                />
                {MOVING_AVERAGES.filter((windowSize) => movingAverages[windowSize]).map((windowSize) => (
                  <Line
                    key={windowSize}
                    type="monotone"
                    dataKey={`MA${windowSize}`}
                    name={`${windowSize}-day average`}
                    stroke={windowSize === 50 ? '#f59e0b' : windowSize === 100 ? '#8b5cf6' : '#10b981'}
                    strokeWidth={1.5}
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                ))}
              </AreaChart>
            ) : (
              <BarChart data={data} margin={{ top: 16, right: 12, bottom: 4, left: 4 }}>
                <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                <XAxis
                  dataKey="Date"
                  tickFormatter={(value) => displayDate(value, period)}
                  minTickGap={34}
                  tick={{ fill: 'var(--muted)', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  width={72}
                  tickFormatter={(value) => Number(value).toLocaleString('en-IN', { notation: 'compact' })}
                  tick={{ fill: 'var(--muted)', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip content={<ChartTooltip chartType={chartType} period={period} />} />
                <Bar dataKey="Volume" fill={color} fillOpacity={0.7} radius={[3, 3, 0, 0]} />
              </BarChart>
            )}
          </ResponsiveContainer>
        )}
      </div>
      <p className="chart-caption">
        Hover or tap a data point to inspect its value. Provider history · {chartSources.join(', ') || 'source details shown in company snapshot'}.
      </p>
    </section>
  );
}
