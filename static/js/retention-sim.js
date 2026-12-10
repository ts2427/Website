// Retention save-program simulator: pure functions (ANALYSIS_PLAN §10 D34; exploratory).
// Same formulas as playbook/margin_sensitivity.customer_value and playbook/sensitivity.py (§10 D10, D32):
//   customer value       V = m · r / (1 + i − r),  r = 1 − monthly churn,  i = (1 + annual discount)^(1/12) − 1
//   90-day churn         p = k · (1 − (1 − monthly churn)^3), k = churn of the customers called ÷ average
//                        (config placeholders.contacted_churn_multiplier, PLACEHOLDER; k = 1 is the whole base)
//   net value per contact = p·γ·(V − δ) − c − (1 − p)·δ − (1 − p)·b·V
//   break-even save rate  γ* = (c + (1 − p)·δ + (1 − p)·b·V) / (p·(V − δ))
//   break-even backfire   b* = (p·γ·(V − δ) − c − (1 − p)·δ) / ((1 − p)·V)
// δ (offer cost) is the registered Chapter 4 value (v2.2 numbering), $10.
var SIM = (function () {
  var OFFER = 10;
  function monthlyDiscount(annual) { return Math.pow(1 + annual, 1 / 12) - 1; }
  function customerValue(margin, churn, annual) {
    var r = 1 - churn, i = monthlyDiscount(annual);
    return margin * r / (1 + i - r);
  }
  function windowChurn(churn, months) { return 1 - Math.pow(1 - churn, months); }
  function compute(inp) {
    // inp: {margin, churn, saveRate, callCost, backfire (probability, not points), annual, offer?, multiplier?}
    var d = (inp.offer === undefined) ? OFFER : inp.offer;
    var V = customerValue(inp.margin, inp.churn, inp.annual);
    var k = (inp.multiplier === undefined) ? 1 : inp.multiplier;
    var p = k * windowChurn(inp.churn, 3);
    var net = p * inp.saveRate * (V - d) - inp.callCost - (1 - p) * d - (1 - p) * inp.backfire * V;
    var beSave = (inp.callCost + (1 - p) * d + (1 - p) * inp.backfire * V) / (p * (V - d));
    var beBackfire = (p * inp.saveRate * (V - d) - inp.callCost - (1 - p) * d) / ((1 - p) * V);
    return {customerValue: V, p90: p, netPerContact: net, breakevenSaveRate: beSave, breakevenBackfire: beBackfire,
            monthlyDiscount: monthlyDiscount(inp.annual), offer: d, multiplier: k};
  }
  return {compute: compute, customerValue: customerValue, windowChurn: windowChurn, OFFER: OFFER};
})();
