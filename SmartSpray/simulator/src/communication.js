/**
 * WebSocket communication interface for integrating the SmartSpray simulator
 * with the Python intelligent agent.
 *
 * Default endpoint: ws://localhost:8765
 * (Can be overridden via URL query parameter, e.g. ?ws=ws://localhost:9000)
 *
 * Incoming JSON commands (Agent -> Simulator):
 *   { "command": "start_spray" }
 *   { "command": "stop_spray" }
 *   { "command": "get_status" }
 *
 * Outgoing JSON messages (Simulator -> Agent):
 *   { "type": "status", "spraying": bool, "durationSeconds": number, "angleDegrees": number, "modelLoaded": bool, "timestamp": string }
 *   { "type": "ack", "command": string, "ok": bool, "spraying": bool }
 */
export const DEFAULT_WS_URL = 'ws://localhost:8765';

export class AgentCommunication {
  constructor({
    onStatusChange,
    onCommand,
    reconnectDelayMs = 3000,
    autoReconnect = true,
  } = {}) {
    this.onStatusChange = onStatusChange ?? (() => {});
    this.onCommand = onCommand ?? (() => {});
    this.reconnectDelayMs = reconnectDelayMs;
    this.autoReconnect = autoReconnect;

    this.socket = null;
    this.url = DEFAULT_WS_URL;
    this.status = 'disconnected';
    this._manualClose = false;
    this._reconnectTimer = null;
  }

  connect(url = DEFAULT_WS_URL) {
    this.url = url;
    this._manualClose = false;
    this._clearReconnectTimer();

    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN ||
        this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.setStatus('connecting');

    try {
      const ws = new WebSocket(this.url);
      this.socket = ws;

      ws.addEventListener('open', () => {
        if (this.socket !== ws) return;
        console.log(`[SmartSpray] Connected to intelligent agent at ${this.url}`);
        this.setStatus('connected');
      });

      ws.addEventListener('message', (event) => {
        this._handleMessage(event.data);
      });

      ws.addEventListener('error', () => {
        // Browsers emit 'close' right after 'error'; avoid noisy duplicate logs
        if (this.status !== 'disconnected') {
          this.setStatus('disconnected');
        }
      });

      ws.addEventListener('close', () => {
        if (this.socket !== ws) return;
        this.socket = null;
        this.setStatus('disconnected');

        if (this.autoReconnect && !this._manualClose) {
          this._scheduleReconnect();
        }
      });
    } catch (error) {
      console.warn('[SmartSpray] WebSocket connection error:', error);
      this.setStatus('disconnected');
      if (this.autoReconnect && !this._manualClose) {
        this._scheduleReconnect();
      }
    }
  }

  send(payload) {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
      return false;
    }

    try {
      this.socket.send(JSON.stringify(payload));
      return true;
    } catch (error) {
      console.warn('[SmartSpray] Failed to send WebSocket message:', error);
      return false;
    }
  }

  disconnect() {
    this._manualClose = true;
    this._clearReconnectTimer();

    if (this.socket) {
      const ws = this.socket;
      this.socket = null;
      ws.close();
    }

    this.setStatus('disconnected');
  }

  setStatus(status) {
    if (this.status === status) return;
    this.status = status;
    this.onStatusChange(status);
  }

  _handleMessage(rawData) {
    let message;
    try {
      message = JSON.parse(rawData);
    } catch {
      console.warn('[SmartSpray] Ignored non-JSON WebSocket message:', rawData);
      return;
    }

    if (!message || typeof message.command !== 'string') {
      console.warn('[SmartSpray] Ignored WebSocket message missing "command":', message);
      return;
    }

    this.onCommand(message);
  }

  _scheduleReconnect() {
    this._clearReconnectTimer();
    this._reconnectTimer = window.setTimeout(() => {
      if (!this._manualClose) {
        this.connect(this.url);
      }
    }, this.reconnectDelayMs);
  }

  _clearReconnectTimer() {
    if (this._reconnectTimer !== null) {
      window.clearTimeout(this._reconnectTimer);
      this._reconnectTimer = null;
    }
  }
}
