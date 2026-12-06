import { formatPrice, finiteNumber } from '../api.js';

function display(value, suffix = '') {
  if (value === null || value === undefined || value === '' || value === 'N/A') return 'N/A';
  return `${value}${suffix}`;
}

function price(value) {
  return finiteNumber(value) === null ? 'N/A' : formatPrice(value);
}

function Metric({ label, value }) {
  return (
    <div className="metric-tile">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export default function AnalysisReport({ report = {}, stock = {}, timeframeLabel = 'Swing trade (2–8 weeks)' }) {
  const profile = stock.stock_profile || {};
  const hasMarketData = finiteNumber(stock.current_price) !== null
    || (Array.isArray(stock.hist_json) && stock.hist_json.some((row) => finiteNumber(row?.Close) !== null));
  const dataUnavailable = stock.data_status === 'unavailable' || !hasMarketData;
  const decision = dataUnavailable ? 'DATA UNAVAILABLE' : report.decision || 'WAIT FOR DIP';
  const decisionClass = decision.toLowerCase().replaceAll(' ', '-');
  const pe = finiteNumber(report.pe_ratio);
  const pb = finiteNumber(report.pb_ratio);
  const cmp = finiteNumber(report.cmp);
  const target1 = finiteNumber(report.target1);
  const target2 = finiteNumber(report.target2);
  const stop = finiteNumber(report.stop_loss);
  const downside = finiteNumber(report.downside_pct);
  const upside = finiteNumber(report.upside_pct);
  const riskReward = finiteNumber(report.risk_reward);

  return (
    <section className="panel report-panel" aria-labelledby="report-title">
      <div className="report-heading">
        <div>
          <span className="eyebrow">Research brief</span>
          <h2 id="report-title">Techno-fundamental analysis</h2>
          <p>{profile.exchange || 'NSE'}: {stock.symbol} · {timeframeLabel}</p>
        </div>
        <span className={`verdict-badge verdict-${decisionClass}`}>{decision}</span>
      </div>
      {dataUnavailable && (
        <p className="analysis-note data-unavailable" role="status">
          Trade timing and verdict are withheld because no usable market data is available.
        </p>
      )}

      <div className="analysis-grid">
        <article className="analysis-card">
          <div className="analysis-card-heading"><span>01</span><h3>Business moat & quality</h3></div>
          <details className="business-summary">
            <summary>Business model and company overview</summary>
            <p>{profile.summary || 'Business summary is unavailable from the current data feed.'}</p>
          </details>
          <div className="metric-grid">
            <Metric label="Sector / industry" value={`${profile.sector || 'N/A'} / ${profile.industry || 'N/A'}`} />
            <Metric label="ROCE / ROE" value={`${display(report.roce)} / ${display(report.roe)}`} />
            <Metric label="Promoter holding" value={display(report.promoter_holding)} />
            <Metric label="Market cap / debt" value={`${display(report.market_cap)} / ${display(report.debt)}`} />
            <Metric label="5Y sales / profit CAGR" value={`${display(report.sales_growth)} / ${display(report.profit_growth)}`} />
          </div>
          <p className="analysis-note">Debt-to-equity, interest coverage, cash-flow conversion, promoter pledging, working capital, and detailed filing commentary are unavailable from the current market-data feed.</p>
        </article>

        <article className="analysis-card">
          <div className="analysis-card-heading"><span>02</span><h3>Valuation & margin of safety</h3></div>
          <div className="metric-grid">
            <Metric label="Current P/E" value={pe === null ? 'N/A' : `${pe.toFixed(2)}x`} />
            <Metric label="P/B" value={pb === null ? 'N/A' : `${pb.toFixed(2)}x`} />
            <Metric label="5Y median P/E" value="N/A" />
            <Metric label="PEG ratio" value="N/A" />
          </div>
          <p className="analysis-note">Valuation is provisional until historical multiples, peer valuations, and verified expected earnings growth are available.</p>
        </article>

        <article className="analysis-card">
          <div className="analysis-card-heading"><span>03</span><h3>Bull case vs. bear case</h3></div>
          <div className="bull-bear-grid">
            <div className="bull-case">
              <h4>Bull catalysts</h4>
              <ol>
                <li>A close above {report.resistance == null ? 'unavailable resistance' : price(report.resistance)} with confirmation volume.</li>
                <li>20-DMA to 50-DMA to 200-DMA bullish alignment with sustained strength.</li>
                <li>Verified earnings-growth acceleration and valuation re-rating.</li>
              </ol>
            </div>
            <div className="bear-case">
              <h4>Bear risks</h4>
              <ol>
                <li>A close below {stop == null ? 'the unavailable invalidation level' : price(stop)}.</li>
                <li>Valuation or growth assumptions remain unverified in the current data feed.</li>
                <li>Balance-sheet, governance, margin, or sector risks may emerge in filings.</li>
              </ol>
            </div>
          </div>
        </article>

        <article className="analysis-card">
          <div className="analysis-card-heading"><span>04</span><h3>Technical trend & momentum</h3></div>
          <div className="metric-grid">
            <Metric label="CMP" value={price(report.cmp)} />
            <Metric label="20-DMA" value={price(report.dma20)} />
            <Metric label="50-DMA" value={price(report.dma50)} />
            <Metric label="200-DMA" value={price(report.dma200)} />
            <Metric label="RSI (14)" value={finiteNumber(report.rsi) === null ? 'N/A' : Number(report.rsi).toFixed(1)} />
            <Metric label="Volume trend" value={display(report.volume_trend)} />
          </div>
          <p><strong>Trend:</strong> {display(report.ma_status)}</p>
          <p><strong>Momentum:</strong> {display(report.rsi_note)}. <strong>Timing:</strong> {display(report.timing)}.</p>
          <p><strong>Pattern:</strong> {display(report.chart_pattern)}</p>
        </article>

        <article className="analysis-card">
          <div className="analysis-card-heading"><span>05</span><h3>Actionable trade plan</h3></div>
          <div className="metric-grid">
            <Metric label="Ideal entry zone" value={report.support == null || cmp === null ? 'N/A' : `${price(report.support)} – ${price(cmp)}`} />
            <Metric label="Stop-loss" value={stop === null ? 'N/A' : `Close below ${price(stop)}`} />
            <Metric label="Target 1" value={price(target1)} />
            <Metric label="Target 2" value={price(target2)} />
            <Metric label="Downside risk" value={downside === null ? 'N/A' : `-${downside.toFixed(2)}%`} />
            <Metric label="Upside to T1" value={upside === null ? 'N/A' : `+${upside.toFixed(2)}%`} />
            <Metric label="Risk : reward" value={riskReward === null ? 'N/A' : `1 : ${riskReward.toFixed(2)}`} />
          </div>
          <p className="analysis-note">Consider split entries near support and only after confirmation. Skip setups with risk-to-reward worse than 1:2.</p>
        </article>

        <article className="analysis-card verdict-card">
          <div className="analysis-card-heading"><span>06</span><h3>Final verdict</h3></div>
          <ul className="verdict-list">
            <li><strong>Business quality:</strong> {display(report.roe)} ROE / {display(report.roce)} ROCE available; deeper filing quality is unavailable.</li>
            <li><strong>Valuation:</strong> {pe === null ? 'P/E is unavailable' : `P/E is ${pe.toFixed(2)}x`}; margin of safety needs historical and peer data.</li>
            <li><strong>Chart timing:</strong> {display(report.ma_status)}. {display(report.timing)}.</li>
          </ul>
          <div className="final-decision"><span>Decision</span><strong>{decision}</strong></div>
        </article>
      </div>
      <p className="analysis-disclaimer">Not investment advice. Analysis uses available market data and calculated indicators; verify public filings before investing.</p>
    </section>
  );
}
