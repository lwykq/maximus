// The frame around one widget: feeds it stats, saves its state, reports errors, and lets you drag it.
const slug = new URLSearchParams(location.search).get("slug"), frame = document.getElementById("frame");
const post = (action, body = {}) => fetch(`/api/widgets/${slug}/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
let reported = false, saving = 0, polling = false;  // only watches the PC if the widget asked to
const report = error => { if (!reported) { reported = true; post("report", { error }); } };

addEventListener("message", e => {
  if (e.source !== frame.contentWindow || !e.data) return;
  if (e.data.error) report(e.data.error);
  if (e.data.want === "stats" && !polling) { polling = true; stats(); }
  if (e.data.save) { clearTimeout(saving); saving = setTimeout(() => post("state", { state: e.data.save }), 300); }
});
frame.onload = () => setTimeout(() => report(""), 1200);
frame.src = `/widget-frame/${encodeURIComponent(slug)}`;

async function stats() {
  if (!document.hidden) try {
    const s = await (await fetch("/api/stats?light=1")).json();
    frame.contentWindow.postMessage({ stats: { cpu: s.cpu, ram: s.ram.percent, gpu: s.gpu?.percent ?? null, gpu_temp: s.gpu?.temp_c ?? null, disk_free_gb: s.disk.free_gb, app: s.app } }, "*");
  } catch { /* the app is restarting */ }
  setTimeout(stats, 2000);
}
document.getElementById("close").onclick = () => post("hide");
addEventListener("mouseup", () => setTimeout(() => post("moved"), 150));
