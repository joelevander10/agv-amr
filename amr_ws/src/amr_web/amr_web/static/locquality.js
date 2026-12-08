// Localisation quality along the routes (2026-12-07): GET /api/maps/<id>/<rev>/loc_quality.
// The localization monitor grades every 0.5 m block the AMR drives on a revision by how much of
// its scan lies on mapped walls and where it had to correct or lost its position
// (amr_localization.loc_quality). Shared by the Routes and Edit areas pages; needs mapview.js.
const LQ_GRADE = ['good', 'weak', 'bad'];
const lqFill = grade => [INK.pose, INK.preview, INK.stop][grade] || INK.ink3;
async function lqFetch(mapId, rev) {
  const { status, data } = await apiGet(`/api/maps/${mapId}/${rev}/loc_quality`);
  return status === 200 && data && data.available ? data : null;
}
// The graded blocks as squares under the routes: green = good, yellow = weak, red = bad.
function lqDraw(v, data) {
  if (!data || !data.blocks) return;
  const s = data.block_m / 2;
  data.blocks.forEach(([x, y, grade]) => {
    v.fillPolygon([[x - s, y - s], [x + s, y - s], [x + s, y + s], [x - s, y + s]], alpha(lqFill(grade), grade ? 0.5 : 0.25), null);
  });
}
// One line for the page: how much was recorded, and the counts per grade.
function lqSummary(data) {
  if (!data) return 'Nothing recorded on this revision yet: the AMR learns it while it runs routes on it (localised READY).';
  const n = [0, 0, 0];
  data.blocks.forEach(b => { if (n[b[2]] !== undefined) n[b[2]] += 1; });
  return `${data.samples} scan checks, last ${data.updated}; ${n[0]} good, ${n[1]} weak, ${n[2]} bad stretches of ${num(data.block_m, 1)} m. Older checks fade (half every 7 days).`;
}
// What a spot row says: its grade, fit, corrections and losses.
function lqSpotText(sp) {
  const fit = sp.fit === null || sp.fit === undefined ? '–' : `${Math.round(sp.fit * 100)} %`;
  return `${sp.grade} · fit ${fit}${sp.corrections >= 0.5 ? ` · ${num(sp.corrections, 0)} correction(s)` : ''}${sp.losses >= 0.5 ? ` · ${num(sp.losses, 0)} loss(es)` : ''}`;
}
