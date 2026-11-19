"""Render interactive animated paper-concept graphs."""

import json
from typing import Any


_GRAPH_VERSION = "1.49.3"


def render_graph(
    graph: dict[str, Any], height: int = 640, mode: str = "hub"
) -> None:
    """Render a safe, interactive force graph within a Streamlit HTML component."""
    import streamlit.components.v1 as components

    graph_json = json.dumps(graph, ensure_ascii=True).replace("<", "\\u003c")
    safe_height = max(320, min(int(height), 1200))
    safe_mode = json.dumps(mode if mode in {"hub", "compare"} else "hub").replace(
        "<", "\\u003c"
    )
    html = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <script src="https://cdn.jsdelivr.net/npm/force-graph@{_GRAPH_VERSION}/dist/force-graph.min.js"></script>
  <style>
    * {{ box-sizing: border-box; }}
    html, body, #frame {{ width: 100%; height: 100%; margin: 0; overflow: hidden; }}
    body {{ color: #e6f1ff; background: transparent; font: 13px Inter, system-ui, sans-serif; }}
    #frame {{ position: relative; border: 1px solid rgba(0,229,255,.2); border-radius: 18px; }}
    #graph {{ position: absolute; inset: 0; }}
    #frame::before {{ content: ""; position: absolute; inset: 0; z-index: 1; pointer-events: none;
      background-image: linear-gradient(rgba(0,229,255,.035) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0,229,255,.035) 1px, transparent 1px);
      background-size: 32px 32px; border-radius: inherit; }}
    .corner {{ position: absolute; z-index: 3; width: 18px; height: 18px; pointer-events: none;
      border-color: rgba(0,229,255,.8); border-style: solid; }}
    .tl {{ top: 8px; left: 8px; border-width: 1px 0 0 1px; }}
    .tr {{ top: 8px; right: 8px; border-width: 1px 1px 0 0; }}
    .bl {{ bottom: 8px; left: 8px; border-width: 0 0 1px 1px; }}
    .br {{ bottom: 8px; right: 8px; border-width: 0 1px 1px 0; }}
    #toolbar {{ position: absolute; z-index: 4; right: 18px; top: 16px; }}
    button {{ color: #e6f1ff; background: rgba(17,26,46,.86); border: 1px solid rgba(0,229,255,.4);
      border-radius: 8px; padding: 7px 12px; cursor: pointer; }}
    button:hover {{ border-color: #00e5ff; }}
    #detail, #tooltip {{ position: absolute; z-index: 5; max-width: min(360px, calc(100% - 32px));
      padding: 12px 14px; border: 1px solid rgba(0,229,255,.35); border-radius: 12px;
      color: #e6f1ff; background: rgba(10,15,30,.92); box-shadow: 0 8px 26px #0008;
      backdrop-filter: blur(12px); overflow-wrap: anywhere; }}
    #detail {{ left: 18px; bottom: 18px; max-height: 48%; overflow: auto; display: none; }}
    #detail h3 {{ margin: 0 0 7px; color: #00e5ff; font-size: 15px; }}
    #detail p {{ margin: 5px 0; line-height: 1.45; white-space: pre-wrap; }}
    #tooltip {{ display: none; pointer-events: none; padding: 7px 10px; }}
    #legend {{ position: absolute; z-index: 4; left: 18px; top: 16px; display: flex; flex-wrap: wrap;
      gap: 6px 12px; max-width: calc(100% - 150px); color: #c3d1e6; font-size: 11px; }}
    .legend-item {{ display: inline-flex; gap: 5px; align-items: center; }}
    .swatch {{ width: 8px; height: 8px; display: inline-block; border-radius: 50%; box-shadow: 0 0 7px currentColor; }}
    @media (max-width: 560px) {{
      #legend {{ max-width: calc(100% - 28px); top: 52px; }}
      #toolbar {{ top: 12px; right: 14px; }}
      #detail {{ max-height: 42%; }}
    }}
  </style>
</head>
<body>
  <div id="frame" style="height:{safe_height}px">
    <div id="graph"></div>
    <i class="corner tl"></i><i class="corner tr"></i><i class="corner bl"></i><i class="corner br"></i>
    <div id="legend"></div>
    <div id="toolbar"><button id="reset" type="button">Reset view</button></div>
    <div id="tooltip"></div>
    <aside id="detail" aria-live="polite"></aside>
  </div>
  <script>
  (() => {{
    const data = {graph_json};
    const mode = {safe_mode};
    const colors = {{
      methods: "#00E5FF", datasets: "#7C4DFF", findings: "#2ECC71",
      limitations: "#FFB020", topics: "#FF5FA2", shared: "#FFFFFF",
      paper: "#B8F5FF"
    }};
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const frame = document.getElementById("frame");
    const tooltip = document.getElementById("tooltip");
    const detail = document.getElementById("detail");
    const graphNodes = data.nodes || [];
    graphNodes.forEach((node, index) => {{ node._enteredAt = performance.now() + index * 45; }});
    const categoryNames = {{ methods: "Methods", datasets: "Datasets", findings: "Findings",
      limitations: "Limitations", topics: "Topics", shared: "Shared", paper: "Paper" }};
    const legend = document.getElementById("legend");
    [...new Set(graphNodes.map(node => node.type === "shared" ? "shared" :
      (node.type === "paper" ? "paper" : node.category)).filter(Boolean))].forEach(category => {{
        const item = document.createElement("span");
        item.className = "legend-item";
        const swatch = document.createElement("i");
        swatch.className = "swatch";
        swatch.style.color = colors[category] || colors.paper;
        swatch.style.background = colors[category] || colors.paper;
        const label = document.createElement("span");
        label.textContent = categoryNames[category] || category;
        item.append(swatch, label);
        legend.append(item);
      }});
    function showDetail(node) {{
      if (!node) {{ detail.style.display = "none"; return; }}
      detail.replaceChildren();
      const heading = document.createElement("h3");
      heading.textContent = node.label || "Untitled";
      detail.append(heading);
      const addLine = (label, value) => {{
        if (value === undefined || value === null || value === "") return;
        const line = document.createElement("p");
        line.textContent = label + ": " + value;
        detail.append(line);
      }};
        if (node.type === "category") {{
          addLine("Category", categoryNames[node.category] || node.category);
          const related = graphNodes.filter(item =>
            item.category === node.category && item.type !== "category" && item.type !== "paper");
          const line = document.createElement("p");
          line.textContent = related.length
            ? "Concepts: " + related.map(item => item.label).join(", ")
            : "No concepts were extracted for this category.";
          detail.append(line);
        }} else if (node.type !== "paper") {{
        addLine("Category", categoryNames[node.category] || node.category);
        }}
      addLine("Evidence", node.evidence);
      addLine("Page", node.page);
      if (node.shared_count > 1) addLine("Shared by", (node.papers || []).join(", "));
      else if (node.type === "paper") addLine("Paper", node.label);
      detail.style.display = "block";
    }}
    function colorFor(node) {{
      if (node.type === "shared") return colors.shared;
      return colors[node.category] || colors.paper;
    }}
    const graph = ForceGraph()(document.getElementById("graph"))
      .graphData(data)
      .backgroundColor("rgba(0,0,0,0)")
      .nodeId("id")
      .nodeVal(node => node.size || 6)
      .nodeLabel(() => "")
      .nodeCanvasObject((node, ctx, globalScale) => {{
        const elapsed = Math.max(0, performance.now() - node._enteredAt);
        const enter = reducedMotion ? 1 : Math.min(1, elapsed / 420);
        const ease = 1 - Math.pow(1 - enter, 3);
        const radius = Math.max(2, (node.size || 6) * .55) * ease;
        const color = colorFor(node);
        const isPulse = (mode === "hub" && node.type === "paper") ||
          (mode === "compare" && node.type === "shared");
        const pulse = isPulse && !reducedMotion ? 1 + .13 * Math.sin(performance.now() / 360) : 1;
        ctx.save();
        ctx.globalAlpha = ease;
        ctx.translate(node.x, node.y);
        ctx.scale(pulse, pulse);
        ctx.shadowColor = color;
        ctx.shadowBlur = isPulse ? 22 : 12;
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(0, 0, radius, 0, Math.PI * 2);
        ctx.fill();
        if (isPulse) {{
          ctx.shadowBlur = 0;
          ctx.strokeStyle = color;
          ctx.globalAlpha = ease * .55;
          ctx.lineWidth = 1.2 / globalScale;
          ctx.beginPath();
          ctx.arc(0, 0, radius + 5 + (reducedMotion ? 0 : (performance.now() / 35) % 8), 0, Math.PI * 2);
          ctx.stroke();
        }}
        ctx.globalAlpha = ease;
        ctx.shadowBlur = 0;
        ctx.fillStyle = "#e6f1ff";
        ctx.font = `${{Math.max(10, 12 / globalScale)}}px Inter, system-ui, sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        const label = String(node.label || "");
        const maxLength = node.type === "paper" ? 22 : node.type === "category" ? 14 : 18;
        ctx.fillText(
          label.length > maxLength ? label.slice(0, maxLength - 1) + "…" : label,
          0,
          radius + 4
        );
        ctx.restore();
      }})
      .linkCurvature(link => link.type === "cites" ? .2 : .08)
      .linkCanvasObjectMode(() => "replace")
      .linkCanvasObject((link, ctx, globalScale) => {{
        const source = link.source, target = link.target;
        if (typeof source !== "object" || typeof target !== "object") return;
        const dx = target.x - source.x, dy = target.y - source.y;
        const length = Math.hypot(dx, dy) || 1;
        const curve = length * (link.type === "cites" ? .2 : .08);
        const cx = (source.x + target.x) / 2 - (dy / length) * curve;
        const cy = (source.y + target.y) / 2 + (dx / length) * curve;
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(source.x, source.y);
        ctx.quadraticCurveTo(cx, cy, target.x, target.y);
        ctx.strokeStyle = link.type === "cites" ? "rgba(255,176,32,.55)" : "rgba(0,229,255,.28)";
        ctx.lineWidth = 1 / globalScale;
        if (link.type === "cites") ctx.setLineDash([4 / globalScale, 4 / globalScale]);
        ctx.stroke();
        ctx.restore();
      }})
      .linkDirectionalParticles(link => reducedMotion || link.type === "cites" ? 0 : 2)
      .linkDirectionalParticleWidth(1.7)
      .linkDirectionalParticleSpeed(.003)
      .linkDirectionalParticleColor(link =>
        colors[(typeof link.target === "object" ? link.target.category : "methods")] || "#00E5FF")
      .onNodeHover((node, previous, event) => {{
        if (!node) {{ tooltip.style.display = "none"; return; }}
        tooltip.textContent = node.label || "";
        tooltip.style.display = "block";
        const bounds = frame.getBoundingClientRect();
        const x = event ? event.clientX - bounds.left : 20;
        const y = event ? event.clientY - bounds.top : 20;
        tooltip.style.left = Math.max(8, Math.min(x + 12, bounds.width - tooltip.offsetWidth - 8)) + "px";
        tooltip.style.top = Math.max(8, Math.min(y + 12, bounds.height - tooltip.offsetHeight - 8)) + "px";
      }})
      .onNodeClick(node => {{
        showDetail(node);
        graph.centerAt(node.x, node.y, 700);
        graph.zoom(Math.max(graph.zoom(), 1.8), 700);
      }});
    const charge = graph.d3Force("charge");
    if (charge) charge.strength(-220);
    const linkForce = graph.d3Force("link");
    if (linkForce) linkForce.distance(link => link.type === "category" ? 160 : 90);
    graph.onEngineStop(() => graph.zoomToFit(350, 50));
    graph.d3ReheatSimulation();
    document.getElementById("reset").addEventListener("click", () => {{
      graph.zoomToFit(700, 50);
      showDetail(null);
    }});
  }})();
  </script>
</body>
</html>"""
    components.html(html, height=safe_height, scrolling=False)
