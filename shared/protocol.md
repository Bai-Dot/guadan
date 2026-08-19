# WebSocket Protocol (Electron ↔ Python Engine)

Default endpoint: `ws://127.0.0.1:8765`

## Envelope

```json
{
  "id": "uuid-or-client-id",
  "type": "command|event|response|error",
  "action": "string",
  "payload": {}
}
```

## Commands (UI → Engine)

| action | payload | description |
|--------|---------|-------------|
| `ping` | `{}` | Health check |
| `get_state` | `{}` | Full UI state snapshot |
| `platform.login` | `{platform}` | Open browser for manual login |
| `platform.status` | `{platform}` | Check login / balance / my orders |
| `platform.refresh_orders` | `{platform}` | Refresh my listings |
| `platform.stop` | `{platform}` | Stop platform monitor |
| `monitor.start` | `{job}` | Start market monitor job |
| `monitor.stop` | `{job_id?}` | Stop monitor |
| `monitor.refresh` | `{job_id?}` | Immediate refresh |
| `monitor.update` | `{job}` | Update job config |
| `settings.update` | `{settings}` | Update global settings |
| `logs.clear` | `{}` | Clear action logs |

## Events (Engine → UI)

| action | payload |
|--------|---------|
| `log` | `{time, platform, level, message}` |
| `market.updated` | `{platform, listings, summary, job}` |
| `orders.updated` | `{platform, orders, user, balance}` |
| `status.updated` | `{platform, status, monitoring}` |
| `pricing.decision` | `{platform, target, p2, action, reason}` |
| `compare.updated` | `{source_job_id, dd373_job_id, label, compare, platform_listings, dd373_listings}` |
| `login.required` | `{platform, message}` |
| `state` | full state object |

## Platforms

- `itembay`
- `itemmania`
- `dd373` (monitor-only, no auto relist)
