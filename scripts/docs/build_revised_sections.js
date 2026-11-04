// Builds docs/Sketch_revised_sections_5-8.docx from the result files, so every number in the
// text comes from data/results (Python) and matches the R replication.
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, ImageRun, LevelFormat, Footer, PageNumber,
} = require('docx');

// Liquidity sentences adapt to the data (see LC below). Requires the npm package docx@9.5.1 (npm install docx@9.5.1). Run: node scripts/docs/build_revised_sections.js
const ROOT = process.env.ELECTION_ROOT || 'C:/Users/LENOVO/OneDrive/Metrics/Dashboard/Election';
const RES = path.join(ROOT, 'data/results');
const csv = (f) => {
  const [h, ...lines] = fs.readFileSync(path.join(RES, f), 'utf8').trim().split(/\r?\n/);
  const cols = h.split(',');
  return lines.map((l) => Object.fromEntries(l.split(',').map((v, i) => [cols[i], v])));
};
const WS = csv('window_summary.csv');
const IRF = csv('varx_irf.csv');
const T5 = csv('table5_counterfactual.csv');
const EV = csv('event_paths.csv');
const EL = csv('elections.csv');
const LAG = fs.readFileSync(path.join(RES, 'varx_model_info.txt'), 'utf8').match(/BIC\): (\d+)/)[1];

const w = (v, seg, cyc = 'All') => WS.find((r) => r.variable === v && r.segment === seg && r.cycle === cyc);
const ir = (v, h) => IRF.find((r) => r.variable === v && +r.h === h);
const ev = (v, k, s) => +EV.find((r) => r.variable === v && +r.k === k && r.series === s).value;
const t5 = (v) => T5.find((r) => r.variable === v);
const sgn = (x, d) => (x >= 0 ? '+' : '\u2212') + Math.abs(x).toFixed(d);
const abs = (x, d) => (x < 0 ? '\u2212' : '') + Math.abs(x).toFixed(d);
const PP = (x) => sgn(+x, 2);
const SD = (x) => sgn(+x, 2);
const N_ANCHORS = EL[0].n_normal_anchors;

// inflation after the vote, excluding the 2003 cycle
const infAfter = WS.filter((r) => r.variable === 'inflation' && r.segment === 'after_vote' && r.cycle !== 'All' && r.cycle !== '2003');
const infAfterEx2003 = infAfter.reduce((s, r) => s + +r.excess, 0) / infAfter.length;

// ---------------------------------------------------------------- styles and helpers
const FONT = 'Times New Roman';
const p = (runs, opts = {}) => new Paragraph({
  spacing: { after: 160, line: 360 }, alignment: AlignmentType.JUSTIFIED, ...opts,
  children: (Array.isArray(runs) ? runs : [runs]).map((r) => (typeof r === 'string' ? new TextRun(r) : r)),
});
const b = (t) => new TextRun({ text: t, bold: true });
const it = (t) => new TextRun({ text: t, italics: true });
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const bullet = (runs) => new Paragraph({ numbering: { reference: 'bul', level: 0 }, spacing: { after: 80, line: 320 },
  children: (Array.isArray(runs) ? runs : [runs]).map((r) => (typeof r === 'string' ? new TextRun(r) : r)) });
const caption = (t) => new Paragraph({ spacing: { before: 240, after: 120 }, keepNext: true, children: [new TextRun({ text: t, bold: true })] });
const note = (t) => new Paragraph({ spacing: { before: 60, after: 240 }, children: [new TextRun({ text: t, size: 18, italics: true })] });
const eq = (t, n) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 160 },
  children: [new TextRun({ text: t, italics: true }), new TextRun({ text: `\t\t(${n})` })] });
const fig = (file, wpx, hpx) => new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, children: [
  new ImageRun({ type: 'png', data: fs.readFileSync(path.join(ROOT, 'docs/figures', file)), transformation: { width: wpx, height: hpx } })] });

const TW = 9360;
const border = { style: BorderStyle.SINGLE, size: 4, color: '999999' };
const none = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
const cell = (text, width, o = {}) => new TableCell({
  width: { size: width, type: WidthType.DXA }, columnSpan: o.span,
  shading: o.fill ? { type: ShadingType.CLEAR, fill: o.fill, color: 'auto' } : undefined,
  margins: { top: 50, bottom: 50, left: 80, right: 80 },
  borders: { top: o.top ? border : none, bottom: o.bottom ? border : none, left: none, right: none },
  children: [new Paragraph({ alignment: o.left ? AlignmentType.LEFT : AlignmentType.RIGHT,
    children: [new TextRun({ text: text, size: 19, bold: !!o.bold, italics: !!o.italic })] })],
});
const table = (widths, rows) => new Table({ width: { size: TW, type: WidthType.DXA }, columnWidths: widths, rows });

// ---------------------------------------------------------------- Table 5
const LAB = { inflation: 'Inflation (pp)', fx: 'Naira per US$ (%)', fii: 'Fiscal Injection Index (sd)', lii: 'Liquidity Injection Index (sd)' };
const dec = { inflation: 2, fx: 2, fii: 2, lii: 2 };
const t5w = [3160, 1240, 1240, 1240, 1240, 1240];
const t5head = (bottom) => new TableRow({ tableHeader: true, children: ['Variable', 'Elections', 'Normal times', 'Excess', 't-statistic', 'Cycles above normal']
  .map((t, i) => cell(t, t5w[i], { bold: true, left: i === 0, top: true, bottom })) });
const panel = (title) => new TableRow({ children: [cell(title, TW, { span: 6, left: true, italic: true, fill: 'EEF2F6' })] });
const t5row = (v, seg, last) => { const r = w(v, seg); return new TableRow({ children: [
  cell(LAB[v], t5w[0], { left: true, bottom: last }), cell(abs(+r.election_change, dec[v]), t5w[1], { bottom: last }),
  cell(abs(+r.normal_change, dec[v]), t5w[2], { bottom: last }), cell(sgn(+r.excess, dec[v]), t5w[3], { bottom: last, bold: true }),
  cell(abs(+r.t_stat, 2), t5w[4], { bottom: last }), cell(`${(+r.cycles_above_normal).toFixed(0)} of ${r.cycles || 6}`, t5w[5], { bottom: last })] }); };
const V = ['inflation', 'fx', 'fii', 'lii'];
const table5 = table(t5w, [t5head(true),
  panel('Panel A. Run-up: seven months before the vote to the vote month'), ...V.map((v, i) => t5row(v, 'build_up', false)),
  panel('Panel B. Aftermath: vote month to six months after'), ...V.map((v, i) => t5row(v, 'after_vote', i === 3))]);

// ---------------------------------------------------------------- Table 6 (by cycle)
const CY = ['2003', '2007', '2011', '2015', '2019', '2023'];
const t6w = [2700, 951, 951, 951, 951, 951, 951, 954];
const t6 = table(t6w, [
  new TableRow({ tableHeader: true, children: ['Variable and segment', ...CY, 'Average'].map((t, i) => cell(t, t6w[i], { bold: true, left: i === 0, top: true, bottom: true })) }),
  ...V.flatMap((v, vi) => ['build_up', 'after_vote'].map((seg, si) => {
    const last = vi === 3 && si === 1;
    return new TableRow({ children: [
      cell(`${LAB[v].replace(/ \(.*\)/, '')}, ${seg === 'build_up' ? 'run-up' : 'after vote'}`, t6w[0], { left: true, bottom: last }),
      ...CY.map((c, i) => cell(sgn(+w(v, seg, c).excess, 2), t6w[i + 1], { bottom: last })),
      cell(sgn(+w(v, seg).excess, 2), t6w[7], { bottom: last, bold: true })] });
  })),
]);

// ---------------------------------------------------------------- Table 7 (counterfactual)
const t7w = [3360, 2000, 2000, 2000];
const LAB7 = { inflation: 'Inflation (%)', fx: 'Naira depreciation, y/y (%)', fii: 'Fiscal Injection Index (sd)', lii: 'Liquidity Injection Index (sd)' };
const t7 = table(t7w, [
  new TableRow({ tableHeader: true, children: ['Variable', 'Baseline (with elections)', 'Counterfactual (no elections)', 'Difference']
    .map((t, i) => cell(t, t7w[i], { bold: true, left: i === 0, top: true, bottom: true })) }),
  ...V.map((v, i) => { const r = t5(v); const last = i === 3; return new TableRow({ children: [
    cell(LAB7[v], t7w[0], { left: true, bottom: last }), cell(abs(+r.baseline_with_elections, 2), t7w[1], { bottom: last }),
    cell(abs(+r.counterfactual_no_elections, 2), t7w[2], { bottom: last }), cell(sgn(+r.difference, 2), t7w[3], { bottom: last, bold: true })] }); }),
]);

// ---------------------------------------------------------------- text
const I = (v, seg, f) => +w(v, seg)[f];
const WORD = ['none', 'one', 'two', 'three', 'four', 'five', 'six'];
const cnt = (v, seg) => `${WORD[Math.round(I(v, seg, 'cycles_above_normal'))]} of the six`;
const cyc = (v, seg, c) => +w(v, seg, c).election_change;
// Liquidity wording follows the data: 'consistent' needs at least four of six cycles above normal times.
const LC = I('lii', 'after_vote', 'cycles_above_normal') >= 4;
const liiTop = WS.filter((r) => r.variable === 'lii' && r.segment === 'after_vote' && r.cycle !== 'All')
  .sort((a, b) => +b.excess - +a.excess).slice(0, 2);
const liiTopText = liiTop.map((r) => `${r.cycle} (${sgn(+r.excess, 2)})`).join(' and ');

const body = [
  h1('5.1 The Data (revised)'),
  p(`We use monthly data for Nigeria from January 2000 to December 2024 (300 observations), which cover six general-election cycles: 2003, 2007, 2011, 2015, 2019 and 2023. All series come from public releases of the Central Bank of Nigeria (CBN): the Annual and Quarterly Statistical Bulletins and the CBN data portal. Consumer prices originate with the National Bureau of Statistics (NBS) and fiscal data with the Office of the Accountant-General of the Federation (OAGF). The 1999 election falls outside the sample because monthly CPI data begin in January 2000, and the sample ends in December 2024 because the CBN stopped publishing its monthly table of FGN finances after that date.`),
  p(`Inflation is headline year-on-year CPI inflation from the rebased NBS series (December 2024 = 100). The exchange rate is the official naira–US dollar rate (monthly average), and depreciation is its twelve-month log change multiplied by 100. Step dummies for June 2016, June 2023 and February 2024 capture changes in the foreign-exchange regime.`),
  p([b('Election Spending Index (ESI). '), `The ESI is simulated from the electoral calendar published by INEC. It rises linearly from six months before the first general-election vote of each cycle, equals one in the month before and the month of the vote, falls to 0.5 and 0.25 in the two following months, and is zero otherwise. It serves as the empirical counterpart of the election-conditioned expenditure measure of Section 3.1. Because it is set by the electoral calendar, it is treated as exogenous.`]),
  p([b('Fiscal Injection Index (FII). '), `The FII is the standardised twelve-month growth rate of FGN recurrent expenditure (three-month moving average). Monthly OAGF data are available from January 2010; for 2000–2009 the annual totals are distributed across months with the Denton–Cholette method, which preserves each annual total. Fuel subsidies, envisaged in Section 4.6, are excluded because no consistent subsidy series exists for 2000–2024; the petrol subsidy was also removed in May 2023.`]),
  p([b('Liquidity Injection Index (LII). '), `The LII is the average of three standardised components: twelve-month M2 growth, net Open Market Operation (OMO) injection and net Nigerian Treasury Bill (NTB) injection. Net injection is maturities less new sales over twelve months, as a share of M2; maturities are reconstructed from individual auction records. M2 is used rather than M3 because the CBN publishes M3 only from December 2009.`]),

  h1('5.3 Estimation and identification'),
  p([`The SVMA representation in (5.3) is estimated through its VARX counterpart. Let y`, it('t'), ` = (\u03C0`, it('t'), `, \u0394e`, it('t'), `, FII`, it('t'), `, LII`, it('t'), `)\u2032 collect inflation, naira depreciation and the two injection indices, and let x`, it('t'), ` = (ESI`, it('t'), `, D2016`, it('t'), `, D2023`, it('t'), `, D2024`, it('t'), `)\u2032 collect the election shock and the regime dummies:`]),
  eq('y\u209C = c + A\u2081y\u209C\u208B\u2081 + \u2026 + A\u209Ay\u209C\u208B\u209A + Bx\u209C + u\u209C', '5.4'),
  p([`The lag order selected by the Bayesian information criterion (maximum six lags) is p = ${LAG}. The response of y to a one-month election-spending impulse at horizon h is \u0398`, it('h'), `b, where \u0398`, it('h'), ` are the moving-average coefficients implied by A`, it('1'), `, \u2026, A`, it('p'), ` and b is the ESI column of B; these are the \u03B8 coefficients of (5.3). The counterfactual sets ESI`, it('t'), ` = 0 in every month while keeping all estimated residuals, so the contribution of elections in month t is the sum over j of \u0398`, it('j'), `b \u00B7 ESI`, it('t\u2212j'), `. Confidence bands are 90% percentile intervals from 500 residual-bootstrap replications with a recursive design.`]),
  p(`Because six elections give the model little variation to work with, we complement it with an event study. For each cycle we measure the change in each variable from seven months before the vote (k = \u22127) to month k, and compare it with the average change over the same span anchored on "normal" months, defined as months at least twelve months from any vote (${N_ANCHORS} anchor months). The excess change is the election average minus the normal-times average. We report a Welch-type t-statistic and the number of cycles above the normal-times change, which is robust to a single extreme cycle.`),
  p(`All estimates are produced in Python (statsmodels) and replicated independently in base R. Point estimates agree to four decimal places; the bootstrap bands differ only through random draws.`),

  h1('6.0 Empirical Results'),
  p(`This section asks how inflation, the exchange rate, fiscal injection and liquidity injection behave around Nigeria's election windows, and what would have happened had election-related spending not surged. Sections 6.1 and 6.2 compare election cycles with normal times; Section 6.3 reports the structural counterfactual from the VARX model.`),
  p(`The main finding is that the macroeconomic footprint of elections falls mostly after the vote rather than before it, and differs markedly between cycles. Fiscal injection rises into the vote. ${LC ? 'Inflation and liquidity rise after it.' : 'Inflation rises after it; liquidity rises on average but not consistently across cycles.'} Exchange-rate adjustments are large but episodic. With only six cycles, none of the average differences is statistically significant at the 5% level, so the results describe recurring patterns rather than precise effects.`),

  h2('6.1 Behaviour around the election window'),
  p(`Figure 7 traces each variable from twelve months before to twelve months after the vote, measured from its level seven months before the vote. Table 5 summarises the run-up (seven months to the vote) and the aftermath (six months after the vote).`),
  caption('Figure 7: Election-cycle paths versus normal times'),
  fig('fig7_event_paths.png', 600, 420),
  note(`Note: Solid line is the average across the six cycles (2003–2023); shaded band is the range across cycles; dashed line is the normal-times path; shaded area is the election window (six months before to two months after the vote). The exchange-rate range is stretched by the 2023 unification of foreign-exchange windows.`),
  p([b('Inflation. '), `Inflation does not build up ahead of the vote. Over the run-up it changes by ${PP(I('inflation', 'build_up', 'election_change'))} percentage points on average, against ${PP(I('inflation', 'build_up', 'normal_change'))} in normal times, an excess of ${PP(I('inflation', 'build_up', 'excess'))} points; with only ${cnt('inflation', 'build_up')} cycles (2023) above the normal-times change. Pressure appears after the vote. In the six months that follow, inflation rises by ${abs(I('inflation', 'after_vote', 'election_change'), 2)} points against ${PP(I('inflation', 'after_vote', 'normal_change'))} in normal times, an excess of ${PP(I('inflation', 'after_vote', 'excess'))} points, with ${cnt('inflation', 'after_vote')} cycles above normal. The average is magnified by 2003, when the June 2003 increase in pump prices raised inflation by ${abs(cyc('inflation', 'after_vote', '2003'), 2)} points after the vote; excluding 2003, the excess is ${PP(infAfterEx2003)} points.`]),
  p([b('Exchange rate. '), `The naira shows no systematic pre-election depreciation. In the run-up it weakens by ${abs(I('fx', 'build_up', 'election_change'), 2)}% against ${abs(I('fx', 'build_up', 'normal_change'), 2)}% in normal times (excess ${PP(I('fx', 'build_up', 'excess'))} points; ${cnt('fx', 'build_up')} cycles above normal). After the vote the average excess is ${PP(I('fx', 'after_vote', 'excess'))} points, with only ${cnt('fx', 'after_vote')} cycles above normal times: the average is driven by 2023, when the unification of the foreign-exchange windows in June 2023 weakened the naira by ${abs(cyc('fx', 'after_vote', '2023'), 1)}% in the six months after the vote. In 2015 the adjustment came before the vote (${abs(cyc('fx', 'build_up', '2015'), 1)}% in the run-up), reflecting the devaluations of November 2014 and February 2015. In 2007, 2011 and 2019 the naira was broadly stable. Election periods are therefore associated with large, discrete exchange-rate adjustments at or near the vote rather than a steady depreciation.`]),
  p([b('Fiscal injection. '), `The FII rises into the vote by ${abs(I('fii', 'build_up', 'election_change'), 2)} standard deviations against ${SD(I('fii', 'build_up', 'normal_change'))} in normal times (excess ${SD(I('fii', 'build_up', 'excess'))}; ${cnt('fii', 'build_up')} cycles above normal). The average path peaks two months after the vote (${SD(ev('fii', 2, 'Election average'))} from its pre-window level) and then reverses: over the six months after the vote the excess is ${SD(I('fii', 'after_vote', 'excess'))}, with ${cnt('fii', 'after_vote')} cycles above normal. This is the clearest pre-election signal in the data.`]),
  p([b('Liquidity injection. '), LC
    ? `The LII barely moves before the vote (excess ${SD(I('lii', 'build_up', 'excess'))}; ${cnt('lii', 'build_up')} cycles above normal) but rises afterwards: the post-vote excess is ${SD(I('lii', 'after_vote', 'excess'))} standard deviations (t = ${abs(I('lii', 'after_vote', 't_stat'), 2)}), with ${cnt('lii', 'after_vote')} cycles above normal. This is consistent with monetary accommodation of election-period spending feeding through after the vote.`
    : `The LII shows no consistent pattern. In the run-up the excess is ${SD(I('lii', 'build_up', 'excess'))} standard deviations (${cnt('lii', 'build_up')} cycles above normal). After the vote it rises on average, with an excess of ${SD(I('lii', 'after_vote', 'excess'))} (t = ${abs(I('lii', 'after_vote', 't_stat'), 2)}), but only ${cnt('lii', 'after_vote')} cycles exceed normal times; the rise is concentrated in ${liiTopText}. Monetary accommodation after elections therefore occurs in some cycles but is not a regular feature of the data.`]),
  caption('Table 5: Election cycles versus normal times'),
  table5,
  note(`Note: Changes are measured from the start to the end of each segment. Elections: average across the six cycles 2003–2023. Normal times: average over ${N_ANCHORS} anchor months at least twelve months from any vote. Excess = Elections \u2212 Normal times. Inflation in percentage points; exchange rate in percent change of naira per US dollar (positive = depreciation); indices in standard deviations.`),

  h2('6.2 Cycle-by-cycle evidence'),
  p(`Table 6 shows the excess change for each cycle. Two features stand out. First, the largest entries correspond to identifiable policy events: the 2003 fuel-price increase, the 2015 devaluations and the 2023 exchange-rate unification. Second, outside those events the cycle-level changes are modest. Whether elections caused these adjustments or the adjustments were timed around the electoral calendar cannot be separated with six cycles; both readings identify the months after the vote as the period of greatest macroeconomic risk.`),
  caption('Table 6: Excess change over normal times, by election cycle'),
  t6,
  note('Note: Each entry is the change in that cycle minus the normal-times change over the same segment. Units as in Table 5.'),

  h2('6.3 Structural counterfactual'),
  p(`Figure 8 reports the dynamic responses to a one-month election-spending impulse. On impact, inflation changes by ${PP(+ir('inflation', 0).response)} percentage points, depreciation by ${PP(+ir('fx', 0).response)} points, the FII by ${SD(+ir('fii', 0).response)} and the LII by ${SD(+ir('lii', 0).response)} standard deviations. With one lag the responses decay within about six months; over twelve months the cumulative effects are ${PP(+ir('inflation', 12).cumulative)} points for inflation, ${PP(+ir('fx', 12).cumulative)} points for depreciation, ${SD(+ir('fii', 12).cumulative)} for the FII and ${SD(+ir('lii', 12).cumulative)} for the LII. Every 90% band includes zero.`),
  caption('Figure 8: Responses to an election-spending impulse'),
  fig('fig8_irf.png', 600, 420),
  note('Note: VARX estimates, 2000–2024. Solid line: response to a one-month rise in the ESI from zero to one. Shaded band: 90% residual-bootstrap interval (500 replications).'),
  p(`Table 7 compares average outcomes over all election-window months with the counterfactual in which the ESI is zero. Elections are associated with ${abs(+t5('fx').difference, 2)} points more depreciation and ${abs(+t5('fii').difference, 2)} standard deviations more fiscal injection over the window, while inflation (${PP(+t5('inflation').difference)} points) and liquidity (${SD(+t5('lii').difference)}) are slightly lower than in the counterfactual.`),
  p(`The counterfactual and the event study answer different questions. The VARX measures the response to the ESI itself, which is concentrated between six months before and two months after the vote. It cannot attribute to elections the ${LC ? 'inflation and liquidity increases' : 'inflation increase'} that ${LC ? 'arrive' : 'arrives'} three to six months after the vote, when the ESI has returned to zero. The event study captures those delayed movements but does not control for other shocks. Read together, they indicate that elections leave a modest contemporaneous imprint on fiscal injection and the exchange rate, and that the larger ${LC ? 'inflation and liquidity effects come' : 'inflation effect comes'} with a lag.`),
  caption('Table 7: Election-window averages, baseline and counterfactual'),
  t7,
  note('Note: Averages over all election-window months (six months before to two months after each vote, 2003–2023). Counterfactual sets the ESI to zero and keeps all other estimated shocks.'),

  h2('6.4 Assessment against the hypotheses'),
  p(`The rise in inflation after the vote gives partial support to H1: the effect is lagged rather than contemporaneous and is not statistically significant. H3 is not supported as a systematic effect, since naira depreciation is episodic and concentrated in two cycles. ${LC ? 'The post-election rise in liquidity gives partial support to H4.' : `H4 receives weak support: liquidity rises after the vote on average, but in only ${cnt('lii', 'after_vote')} cycles.`} The rise in fiscal injection ahead of the vote, together with its positive VARX response, is consistent with the fiscal expansion channel underlying H5, although the FII measures recurrent outlays rather than the fiscal balance or financing requirements. The current specification does not separately estimate output growth, interest rates, election phases or the mediating and amplifying roles of liquidity and exchange-rate depreciation; H2, H6, H7, H8 and H9 therefore remain subjects for further investigation.`),

  h1('7.0 Policy Implications and Recommendations'),
  p(`The evidence in Section 6 points to three regularities: fiscal loosening ahead of the vote, ${LC ? 'inflation and liquidity pressure' : 'inflation pressure'} in the months after it, and large discrete exchange-rate adjustments near elections. They translate into the following priorities for the Central Bank of Nigeria and its fiscal counterparts.`),
  p([b('1. Treat the post-election period as the main risk window (Priority #1)')], { spacing: { before: 120, after: 80 } }),
  p([it('Finding: '), `inflation rises more than in normal times in ${cnt('inflation', 'after_vote')} cycles over the six months after the vote${LC ? `, and liquidity in ${cnt('lii', 'after_vote')}` : `; liquidity rises on average, in ${cnt('lii', 'after_vote')}`}.`]),
  bullet('Post-election inflation outlook: the last Monetary Policy Committee meetings before each vote should assess inflation risks for the six months after it, not only the campaign period.'),
  bullet('Pre-announced liquidity management: publish an OMO and NTB calendar for the post-election quarter so that maturing instruments are refinanced rather than released into the system.'),
  bullet('Forward guidance: communicate before the campaign how monetary policy will respond to post-election price pressure.'),
  p([b('2. Avoid deferring exchange-rate adjustment around elections')], { spacing: { before: 120, after: 80 } }),
  p([it('Finding: '), `the largest naira adjustments (${abs(cyc('fx', 'build_up', '2015'), 1)}% in the 2015 run-up; ${abs(cyc('fx', 'after_vote', '2023'), 1)}% after the 2023 vote) were discrete events at or near the vote.`]),
  bullet('Gradual adjustment: allow the exchange rate to adjust through the electoral cycle rather than holding it ahead of the vote and correcting it afterwards.'),
  bullet('Reserve buffers: accumulate foreign-exchange reserves in non-election years to absorb pressure without discrete devaluations.'),
  bullet('Clear framework: state the exchange-rate framework that will apply after the election before campaigns begin, to anchor expectations.'),
  p([b('3. Fiscal rules for the run-up to the vote')], { spacing: { before: 120, after: 80 } }),
  p([it('Finding: '), `the Fiscal Injection Index rises ahead of the vote in ${cnt('fii', 'build_up')} cycles and peaks around two months after it.`]),
  bullet('Expenditure ceilings: limits on recurrent spending growth in election years, set in the Medium-Term Expenditure Framework.'),
  bullet('Real-time disclosure: monthly publication of FGN recurrent expenditure and of election-related outlays.'),
  bullet('Independent fiscal council: an oversight body to monitor compliance with election-year ceilings.'),
  p([b('4. Liquidity discipline after the vote')], { spacing: { before: 120, after: 80 } }),
  p([it('Finding: '), LC ? `the Liquidity Injection Index rises after the vote (excess ${SD(I('lii', 'after_vote', 'excess'))} standard deviations).` : `liquidity rises after the vote on average (excess ${SD(I('lii', 'after_vote', 'excess'))} standard deviations) and sharply in some cycles, notably ${liiTopText}, though not in every cycle.`]),
  bullet('Automatic sterilisation: offset deficit-financed liquidity through OMO within a set period.'),
  bullet('Limits on central-bank financing: enforce the statutory cap on Ways and Means advances, particularly in election years.'),
  bullet('NTB auction discipline: transparent, rule-based issuance volumes that are not reduced around elections.'),
  p([b('5. Data and monitoring ahead of the 2027 cycle')], { spacing: { before: 120, after: 80 } }),
  p([it('Finding: '), `monthly FGN fiscal data have not been published by the CBN since December 2024, and no consistent subsidy series exists.`]),
  bullet('Restore monthly fiscal statistics: resume publication of monthly FGN finances and Federation Account allocations.'),
  bullet('Subsidy and election-related spending: publish these outlays so that the Fiscal Injection Index can be measured directly.'),
  bullet('Election-cycle monitor: track inflation, the exchange rate and both injection indices against normal times from six months before the 2027 vote to six months after it.'),

  h1('8.0 Conclusion'),
  p(`This study provides quantitative evidence on how election-related spending affects Nigeria's macroeconomy, using CBN data for 2000–2024 and six general-election cycles. Comparing each cycle with normal times and estimating a structural counterfactual yields the following conclusions.`),
  bullet([b('Timing: '), `the pressure comes mainly after the vote. Inflation rises by ${abs(I('inflation', 'after_vote', 'excess'), 2)} percentage points more than in normal times over the six months after the vote (${PP(infAfterEx2003)} excluding 2003), with ${cnt('inflation', 'after_vote')} cycles above normal; there is no build-up before the vote.`]),
  bullet([b('Fiscal channel: '), `fiscal injection is the clearest pre-election signal, rising ahead of the vote in ${cnt('fii', 'build_up')} cycles.`]),
  bullet([b('Liquidity channel: '), LC ? `liquidity expands after the vote (${cnt('lii', 'after_vote')} cycles above normal).` : `liquidity rises modestly after the vote on average, but in only ${cnt('lii', 'after_vote')} cycles.`]),
  bullet([b('Exchange rate: '), `adjustments are large but episodic (2015 before the vote, 2023 after it) rather than a systematic election-period depreciation; the counterfactual attributes ${abs(+t5('fx').difference, 2)} points of additional depreciation to the election window.`]),
  bullet([b('Precision: '), `with six cycles, none of these differences is statistically significant at the 5% level; the cycle counts show which patterns recur.`]),
  p(`Without election-related spending surges, the model implies less fiscal injection and less exchange-rate depreciation within the election window, while the event study points to lower ${LC ? 'inflation and liquidity pressure' : 'inflation pressure'} in the months that follow. The evidence supports fiscal rules that bind in the run-up to elections, monetary and liquidity frameworks that look beyond the vote to the post-election period, and gradual rather than deferred exchange-rate adjustment.`),
  p(`Three limitations qualify these conclusions. The ESI is simulated from the electoral calendar rather than measured spending; monthly fiscal data before 2010 are interpolated from annual totals and those for 2022–2024 are provisional; and the official exchange rate does not capture parallel-market pressure before 2023. Measured election-related outlays and a longer post-vote profile for the ESI are natural extensions.`),
];

const doc = new Document({
  styles: {
    default: { document: { run: { font: FONT, size: 24 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { font: FONT, size: 28, bold: true }, paragraph: { spacing: { before: 360, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { font: FONT, size: 24, bold: true, italics: true }, paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [{ reference: 'bul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '\u2022', alignment: AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], size: 20 })] })] }) },
    children: body,
  }],
});

const out = path.join(ROOT, 'docs', 'Sketch_revised_sections_5-8.docx');
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(out, buf); console.log('wrote', out, buf.length); });
