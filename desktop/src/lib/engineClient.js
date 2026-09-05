/** WebSocket client for Python engine */

export class EngineClient {
  constructor(url = "ws://127.0.0.1:8765") {
    this.url = url;
    this.ws = null;
    this.pending = new Map();
    this.listeners = new Set();
    this.reconnectTimer = null;
    this._id = 0;
    this._manualClose = false;
  }

  onEvent(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  _emit(msg) {
    for (const fn of this.listeners) {
      try {
        fn(msg);
      } catch (e) {
        console.error(e);
      }
    }
  }

  connect() {
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN ||
        this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }
    this._manualClose = false;
    this.ws = new WebSocket(this.url);
    this.ws.onopen = () => {
      this._emit({ type: "event", action: "connected", payload: {} });
    };
    this.ws.onclose = () => {
      this._emit({ type: "event", action: "disconnected", payload: {} });
      // 仅非主动断开时重连，避免 React StrictMode / 卸载后残留第二路连接导致日志翻倍
      if (this._manualClose) return;
      this.reconnectTimer = setTimeout(() => this.connect(), 1500);
    };
    this.ws.onerror = () => {};
    this.ws.onmessage = (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (msg.type === "response" || msg.type === "error") {
        const p = this.pending.get(msg.id);
        if (p) {
          this.pending.delete(msg.id);
          if (msg.type === "error")
            p.reject(new Error(msg.payload?.message || "error"));
          else p.resolve(msg.payload);
        }
      }
      this._emit(msg);
    };
  }

  disconnect() {
    this._manualClose = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      try {
        ws.onclose = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onopen = null;
        ws.close();
      } catch {
        /* ignore */
      }
    }
    this.listeners.clear();
  }

  send(action, payload = {}, opts = {}) {
    return new Promise((resolve, reject) => {
      if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
        reject(new Error("引擎未连接"));
        return;
      }
      const id = `c${++this._id}`;
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, type: "command", action, payload }));
      // 挂单一键改价/上架可达数十分钟；默认 3 分钟对长任务太短 → 前端误判超时像「未响应」
      const longActions = new Set([
        "monitor.refresh_hang",
        "auto_list.run",
        "platform.hide_orders",
        "platform.show_orders",
        "platform.delete_orders",
        "platform.refresh_orders",
        "platform.login",
      ]);
      const timeoutMs =
        Number(opts.timeoutMs) > 0
          ? Number(opts.timeoutMs)
          : longActions.has(action)
            ? 60 * 60 * 1000
            : 180000;
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error("请求超时"));
        }
      }, timeoutMs);
    });
  }
}
