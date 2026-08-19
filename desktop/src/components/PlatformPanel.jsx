import React from "react";
import { fmt } from "../lib/format";
import { isParticipatingOrder, orderStage, stageLabel } from "../lib/orders";

export default function PlatformPanel({

  title,
  status,
  account,
  orders,
  onLogin,
  onStartBrowser,
  onStop,
  onRefresh,
  busy,
  highlight = "",
  subtitle = "我的挂单 · 单号",
}) {
  const monitoring = status?.monitoring;
  const loggedIn = status?.logged_in;
  return (
    <section className={`al-box al-orders-panel ${highlight}`}>
      <div className="al-box-title al-list-head">
        <span>
          <span className="al-ico al-ico-pin" /> {title}
          <span className="al-hint-inline" style={{ marginLeft: 8 }}>
            {subtitle}
          </span>
        </span>
        <div className="al-actions">
          <button className="al-btn al-btn-light" onClick={onLogin} disabled={busy}>
            {loggedIn ? "已登" : "登录"}
          </button>
          <button
            className="al-btn al-btn-light"
            onClick={onStartBrowser}
            disabled={busy}
            title="浏览器被关闭时可重新打开，无需重启客户端"
          >
            启动浏览器
          </button>
          <button className="al-btn al-btn-stop" onClick={onStop} disabled={busy}>
            停止
          </button>
          <button className="al-btn al-btn-light" onClick={onRefresh} disabled={busy}>
            刷新
          </button>
        </div>
      </div>
      <div className="al-row al-meta-row">
        <span
          className={`al-status ${monitoring ? "on" : loggedIn ? "" : ""}`}
        >
          ● {monitoring ? "监控中…" : loggedIn ? "已登录" : "未启动"}
        </span>
        <span className="al-hint-inline">
          用户: <b>{account?.username || "-"}</b>
          {" | "}余额: <b>{account?.balance || "-"}</b>
          {" | "}挂单: <b>{orders?.length || 0}</b>
          {orders?.length > 0 ? (
            <>
              {" "}(
              挂售{" "}
              {orders.filter(isParticipatingOrder).length}
              {" · "}等待支付{" "}
              {
                orders.filter((o) => orderStage(o) === "결제대기").length
              }
              {" · "}正在销售{" "}
              {
                orders.filter((o) => orderStage(o) === "판매진행").length
              }
              )
            </>
          ) : null}
        </span>
      </div>
      <div className="table-wrap al-table-wrap">
        <table className="al-table">
          <thead>
            <tr>
              <th>单号</th>
              <th>游戏</th>
              <th>服务器</th>
              <th>商品</th>
              <th>数量</th>
              <th>总价</th>
              <th>单价</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            {(orders || []).length === 0 ? (
              <tr>
                <td colSpan={8} className="al-empty">
                  暂无挂单
                </td>
              </tr>
            ) : (
              orders.map((o, i) => (
                <tr key={o.order_id || i}>
                  <td className="mono">{o.order_id || o.raw?.order_no || "-"}</td>
                  <td>{o.game || "-"}</td>
                  <td>{o.server || o.raw?.server || "-"}</td>
                  <td className="title" title={o.title}>
                    {o.title}
                  </td>
                  <td>{o.quantity}</td>
                  <td>{fmt(o.total_price)}원</td>
                  <td>{fmt(o.unit_price)}</td>
                  <td title={o.raw?.stage || o.status || ""}>
                    {stageLabel(o)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
