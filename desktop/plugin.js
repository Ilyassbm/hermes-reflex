/**
 * hermes-reflex — Desktop Companion UI (SDK-only, Mire monochrome compatible).
 * Connects directly to the Python half via `plugin.hermes-reflex.*` JSON-RPC.
 */
import { useCallback, useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'
import { host, PALETTE_AREA } from '@hermes/plugin-sdk'

const ID = 'hermes-reflex'
const STYLE_ID = 'hrx-styles'

const CSS = `
.hrx-page {
  height: 100%; overflow-y: auto; box-sizing: border-box;
  max-width: 920px; margin: 0 auto;
  padding: 26px clamp(18px, 4vw, 40px) 48px;
  background: var(--mg-surface, var(--background, #111113));
  color: var(--mg-text, var(--foreground, #f3f3f4));
  font-family: var(--mg-font, -apple-system, BlinkMacSystemFont, system-ui, sans-serif);
}
.hrx-head {
  display: flex; align-items: center; justify-content: space-between;
  gap: 14px; flex-wrap: wrap;
  padding-bottom: 14px; margin-bottom: 16px;
  border-bottom: 1px solid var(--mg-hairline, rgba(255,255,255,.08));
}
.hrx-title-wrap { display: flex; align-items: baseline; gap: 10px; }
.hrx-title { margin: 0; font-size: 20px; font-weight: 600; letter-spacing: -.02em; }
.hrx-sub { font-size: 12px; color: var(--mg-text-3, #8a8a92); font-variant-numeric: tabular-nums; }
.hrx-controls { display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.hrx-seg {
  display: inline-flex; padding: 2px; gap: 2px; border-radius: 9px;
  background: var(--mg-well, #0d0d0f);
  border: 1px solid var(--mg-hairline, rgba(255,255,255,.08));
}
.hrx-seg-btn {
  height: 26px; padding: 0 10px; border: 0; border-radius: 7px;
  background: transparent; color: var(--mg-text-3, #8a8a92);
  font-family: inherit; font-size: 12px; font-weight: 500; cursor: pointer;
}
.hrx-seg-btn[data-on="1"] {
  background: var(--mg-raised-2, #232327);
  color: var(--mg-text, #f3f3f4);
}
.hrx-seg-btn[data-on="1"][data-mode="on"] {
  background: var(--mg-primary, #f3f3f4);
  color: var(--mg-on-primary, #111113);
  font-weight: 600;
}
.hrx-tabs {
  display: flex; align-items: center; justify-content: space-between;
  gap: 10px; flex-wrap: wrap; margin-bottom: 14px;
}
.hrx-btn {
  height: 28px; padding: 0 11px; border-radius: 8px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-raised, #18181b);
  color: var(--mg-text-2, #b4b4ba);
  font-family: inherit; font-size: 12px; font-weight: 500; cursor: pointer;
}
.hrx-btn:hover:not(:disabled) {
  background: var(--mg-raised-2, #232327);
  color: var(--mg-text, #f3f3f4);
}
.hrx-btn:disabled { opacity: .45; cursor: default; }
.hrx-btn-pri {
  background: var(--mg-primary, #f3f3f4);
  border-color: transparent;
  color: var(--mg-on-primary, #111113);
  font-weight: 600;
}
.hrx-btn-pri:hover:not(:disabled) { opacity: .88; color: var(--mg-on-primary, #111113); }
.hrx-btn-sm { height: 24px; padding: 0 8px; font-size: 11.5px; border-radius: 6px; }
.hrx-btn-danger { color: #f06a62; border-color: rgba(240,106,98,.3); }
.hrx-list { display: flex; flex-direction: column; gap: 7px; contain: layout style; }
.hrx-card {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 11px 13px; border-radius: 11px;
  border: 1px solid var(--mg-hairline, rgba(255,255,255,.08));
  background: var(--mg-raised, #18181b);
}
.hrx-card[data-off="1"] { opacity: .58; }
.hrx-tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.hrx-t1 { display: flex; align-items: center; gap: 7px; font-size: 13px; font-weight: 500; }
.hrx-t2 { font-size: 11.5px; color: var(--mg-text-3, #8a8a92); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hrx-tag {
  padding: 1px 6px; border-radius: 5px; font-size: 10px; font-weight: 600;
  background: var(--mg-active, rgba(255,255,255,.08));
  color: var(--mg-text-2, #b4b4ba);
  text-transform: uppercase; letter-spacing: .02em;
}
.hrx-tag-skip { color: #3ecf8e; background: rgba(62,207,142,.13); }
.hrx-tag-blocked { color: #f06a62; background: rgba(240,106,98,.15); }
.hrx-tag-wake { color: #f5b942; background: rgba(245,185,66,.16); }
.hrx-actions { display: inline-flex; align-items: center; gap: 6px; flex: none; }
.hrx-form {
  display: flex; flex-direction: column; gap: 9px;
  padding: 13px; margin-bottom: 12px; border-radius: 11px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-raised, #18181b);
}
.hrx-form-row { display: flex; gap: 8px; flex-wrap: wrap; }
.hrx-in {
  flex: 1 1 180px; height: 32px; padding: 0 10px; border-radius: 8px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-well, #0d0d0f); color: var(--mg-text, #f3f3f4);
  font-family: inherit; font-size: 12.5px; outline: none;
}
.hrx-empty {
  padding: 36px 18px; text-align: center; font-size: 12.5px;
  color: var(--mg-text-3, #8a8a92);
  border-radius: 11px; border: 1px dashed var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-well, #0d0d0f);
}
.hrx-err {
  padding: 10px 12px; margin-bottom: 12px; border-radius: 9px;
  border: 1px solid rgba(240,106,98,.35);
  background: rgba(240,106,98,.1); color: #f5a09a; font-size: 12px;
}
`

function ensureStyles() {
  if (typeof document === 'undefined' || document.getElementById(STYLE_ID)) return
  const style = document.createElement('style')
  style.id = STYLE_ID
  style.textContent = CSS
  document.head.appendChild(style)
}

function relTime(sec) {
  if (!sec) return ''
  const diff = Math.round(Date.now() / 1000 - sec)
  if (diff < 0) {
    const abs = Math.abs(diff)
    if (abs < 60) return `in ${abs}s`
    if (abs < 3600) return `in ${Math.round(abs / 60)}m`
    return `in ${Math.round(abs / 3600)}h`
  }
  if (diff < 60) return 'now'
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`
  return `${Math.floor(diff / 86400)}d ago`
}

function rpc(method, params = {}) {
  const profile = String(host?.state?.profile?.get?.() || 'default')
  return host.request(`plugin.${ID}.${method}`, { profile, ...params }, 12000)
}

function notify(message, kind = 'success') {
  try { host?.notify?.({ kind, message }) } catch {}
}

function ReflexWorkspace() {
  const [tab, setTab] = useState('intentions')
  const [status, setStatus] = useState({ mode: 'observe', rules_enabled: 0, rules_total: 0, intentions_pending: 0, wakeups_last_hour: 0, max_wakeups_per_hour: 12 })
  const [rules, setRules] = useState([])
  const [intentions, setIntentions] = useState([])
  const [audit, setAudit] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [showNewInt, setShowNewInt] = useState(false)
  const [intForm, setIntForm] = useState({ goal: '', due_in_minutes: '15', contains: '' })
  const [showNewRule, setShowNewRule] = useState(false)
  const [ruleForm, setRuleForm] = useState({ name: '', action: 'ignore', source: '', contains: '', cooldown_s: '60' })

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [st, tr, ints, aud] = await Promise.all([
        rpc('status'),
        rpc('tree.get'),
        rpc('intentions.list', { status: 'all' }),
        rpc('audit.list', { limit: 60 })
      ])
      if (st) setStatus(st)
      setRules(Array.isArray(tr?.rules) ? tr.rules : [])
      setIntentions(Array.isArray(ints?.intentions) ? ints.intentions : [])
      setAudit(Array.isArray(aud?.entries) ? aud.entries : [])
    } catch (e) {
      setError(String(e?.message || e || 'hermes-reflex backend is not enabled on this gateway yet.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    ensureStyles()
    void refresh()
  }, [refresh])

  const setMode = async mode => {
    try {
      const res = await rpc('mode.set', { mode })
      if (res) setStatus(res)
      notify(`Reflex mode: ${mode}`)
    } catch (e) {
      notify(String(e?.message || e || 'Failed to update mode'), 'error')
    }
  }

  const createIntention = async e => {
    e.preventDefault()
    if (!intForm.goal.trim()) return
    try {
      const payload = { goal: intForm.goal.trim() }
      const mins = Number(intForm.due_in_minutes)
      if (Number.isFinite(mins) && mins > 0) payload.due_in_minutes = mins
      if (intForm.contains.trim()) payload.on_event = { contains: intForm.contains.trim() }
      await rpc('intentions.create', payload)
      setIntForm({ goal: '', due_in_minutes: '15', contains: '' })
      setShowNewInt(false)
      notify('Intention scheduled')
      await refresh()
    } catch (err) {
      notify(String(err?.message || err || 'Could not create intention'), 'error')
    }
  }

  const createRule = async e => {
    e.preventDefault()
    if (!ruleForm.name.trim()) return
    try {
      const when = {}
      if (ruleForm.source.trim()) when.source = ruleForm.source.trim()
      if (ruleForm.contains.trim()) when.contains = ruleForm.contains.trim()
      await rpc('tree.upsert', {
        name: ruleForm.name.trim(),
        action: ruleForm.action,
        when,
        cooldown_s: Math.max(0, Number(ruleForm.cooldown_s) || 60)
      })
      setRuleForm({ name: '', action: 'ignore', source: '', contains: '', cooldown_s: '60' })
      setShowNewRule(false)
      notify('Reflex rule saved')
      await refresh()
    } catch (err) {
      notify(String(err?.message || err || 'Could not save rule'), 'error')
    }
  }

  return jsxs('section', {
    className: 'hrx-page',
    children: [
      jsxs('header', {
        className: 'hrx-head',
        children: [
          jsxs('div', {
            className: 'hrx-title-wrap',
            children: [
              jsx('h1', { className: 'hrx-title', children: 'Reflex' }),
              jsx('span', {
                className: 'hrx-sub',
                children: `${status.intentions_pending || 0} pending · ${status.rules_enabled || 0}/${status.rules_total || 0} rules · ${status.wakeups_last_hour || 0}/${status.max_wakeups_per_hour || 12} wakes/h`
              })
            ]
          }),
          jsxs('div', {
            className: 'hrx-controls',
            children: [
              jsx('div', {
                className: 'hrx-seg',
                role: 'radiogroup',
                'aria-label': 'Reflex autonomy mode',
                children: ['off', 'observe', 'on'].map(m =>
                  jsx('button', {
                    type: 'button',
                    className: 'hrx-seg-btn',
                    'data-mode': m,
                    'data-on': status.mode === m ? '1' : '0',
                    onClick: () => void setMode(m),
                    children: m === 'off' ? 'Off' : m === 'observe' ? 'Observe' : 'On'
                  }, m)
                )
              }),
              jsx('button', {
                type: 'button',
                className: 'hrx-btn',
                disabled: loading,
                onClick: () => void refresh(),
                children: loading ? 'Loading…' : 'Refresh'
              })
            ]
          })
        ]
      }),

      error ? jsx('div', { className: 'hrx-err', children: error }) : null,

      jsxs('div', {
        className: 'hrx-tabs',
        children: [
          jsx('div', {
            className: 'hrx-seg',
            children: [
              ['intentions', `Intentions (${status.intentions_pending || 0})`],
              ['tree', `Reflex Tree (${rules.length})`],
              ['activity', `Activity (${audit.length})`]
            ].map(([k, lbl]) =>
              jsx('button', {
                type: 'button',
                className: 'hrx-seg-btn',
                'data-on': tab === k ? '1' : '0',
                onClick: () => setTab(k),
                children: lbl
              }, k)
            )
          }),
          tab === 'intentions'
            ? jsx('button', {
                type: 'button',
                className: 'hrx-btn hrx-btn-pri',
                onClick: () => setShowNewInt(v => !v),
                children: showNewInt ? 'Close' : '+ Intention'
              })
            : tab === 'tree'
              ? jsx('button', {
                  type: 'button',
                  className: 'hrx-btn hrx-btn-pri',
                  onClick: () => setShowNewRule(v => !v),
                  children: showNewRule ? 'Close' : '+ Rule'
                })
              : null
        ]
      }),

      tab === 'intentions' && showNewInt
        ? jsxs('form', {
            className: 'hrx-form',
            onSubmit: createIntention,
            children: [
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsx('input', {
                    className: 'hrx-in',
                    placeholder: 'Goal — e.g. Re-check deployment health and report anomalies',
                    value: intForm.goal,
                    onChange: e => setIntForm(f => ({ ...f, goal: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 0 110px' },
                    type: 'number',
                    min: 1,
                    placeholder: 'Minutes',
                    value: intForm.due_in_minutes,
                    onChange: e => setIntForm(f => ({ ...f, due_in_minutes: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 1 180px' },
                    placeholder: 'Or event contains… (optional)',
                    value: intForm.contains,
                    onChange: e => setIntForm(f => ({ ...f, contains: e.target.value }))
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-actions',
                style: { justifyContent: 'flex-end' },
                children: [
                  jsx('button', { type: 'submit', className: 'hrx-btn hrx-btn-pri', children: 'Schedule' })
                ]
              })
            ]
          })
        : null,

      tab === 'tree' && showNewRule
        ? jsxs('form', {
            className: 'hrx-form',
            onSubmit: createRule,
            children: [
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsx('input', {
                    className: 'hrx-in',
                    placeholder: 'Rule name — e.g. Ignore noisy CI heartbeats',
                    value: ruleForm.name,
                    onChange: e => setRuleForm(f => ({ ...f, name: e.target.value }))
                  }),
                  jsxs('select', {
                    className: 'hrx-in',
                    style: { flex: '0 0 130px' },
                    value: ruleForm.action,
                    onChange: e => setRuleForm(f => ({ ...f, action: e.target.value })),
                    children: [
                      jsx('option', { value: 'ignore', children: 'Ignore (0 token)' }),
                      jsx('option', { value: 'notify', children: 'Notify only' }),
                      jsx('option', { value: 'annotate', children: 'Annotate' }),
                      jsx('option', { value: 'wake', children: 'Wake LLM' })
                    ]
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsx('input', {
                    className: 'hrx-in',
                    placeholder: 'Source (optional: telegram, webhook, tool…)',
                    value: ruleForm.source,
                    onChange: e => setRuleForm(f => ({ ...f, source: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    placeholder: 'Text contains…',
                    value: ruleForm.contains,
                    onChange: e => setRuleForm(f => ({ ...f, contains: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 0 110px' },
                    type: 'number',
                    min: 0,
                    placeholder: 'Cooldown (s)',
                    value: ruleForm.cooldown_s,
                    onChange: e => setRuleForm(f => ({ ...f, cooldown_s: e.target.value }))
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-actions',
                style: { justifyContent: 'flex-end' },
                children: [
                  jsx('button', { type: 'submit', className: 'hrx-btn hrx-btn-pri', children: 'Save rule' })
                ]
              })
            ]
          })
        : null,

      tab === 'intentions'
        ? !intentions.length
          ? jsx('div', { className: 'hrx-empty', children: 'No self-scheduled intentions yet. Bots can call leave_intention or you can add one above.' })
          : jsx('div', {
              className: 'hrx-list',
              children: intentions.map(it =>
                jsxs('div', {
                  className: 'hrx-card',
                  'data-off': it.status !== 'pending' ? '1' : '0',
                  children: [
                    jsxs('div', {
                      className: 'hrx-tx',
                      children: [
                        jsxs('div', {
                          className: 'hrx-t1',
                          children: [
                            jsx('span', { children: it.goal }),
                            jsx('span', { className: 'hrx-tag', children: it.status })
                          ]
                        }),
                        jsx('div', {
                          className: 'hrx-t2',
                          children: [
                            it.due_at ? relTime(it.due_at) : null,
                            it.on_event ? `on_event: ${JSON.stringify(it.on_event)}` : null,
                            it.trigger_reason ? `(${it.trigger_reason})` : null
                          ].filter(Boolean).join(' · ') || 'Scheduled'
                        })
                      ]
                    }),
                    it.status === 'pending'
                      ? jsxs('div', {
                          className: 'hrx-actions',
                          children: [
                            jsx('button', {
                              type: 'button',
                              className: 'hrx-btn hrx-btn-sm',
                              onClick: async () => { await rpc('intentions.trigger', { id: it.id }); await refresh() },
                              children: 'Run now'
                            }),
                            jsx('button', {
                              type: 'button',
                              className: 'hrx-btn hrx-btn-sm hrx-btn-danger',
                              onClick: async () => { await rpc('intentions.cancel', { id: it.id }); await refresh() },
                              children: 'Cancel'
                            })
                          ]
                        })
                      : null
                  ]
                }, it.id)
              )
            })
        : null,

      tab === 'tree'
        ? jsx('div', {
            className: 'hrx-list',
            children: rules.map(r =>
              jsxs('div', {
                className: 'hrx-card',
                'data-off': r.enabled ? '0' : '1',
                children: [
                  jsxs('div', {
                    className: 'hrx-tx',
                    children: [
                      jsxs('div', {
                        className: 'hrx-t1',
                        children: [
                          jsx('span', { children: r.name }),
                          jsx('span', { className: `hrx-tag ${r.action === 'ignore' ? 'hrx-tag-skip' : ''}`, children: r.action }),
                          r.builtin ? jsx('span', { className: 'hrx-tag', children: 'built-in' }) : null
                        ]
                      }),
                      jsx('div', {
                        className: 'hrx-t2',
                        children: `P${r.priority} · cooldown ${r.cooldown_s}s · ${r.hit_count || 0} hits · ${JSON.stringify(r.when || {})}`
                      })
                    ]
                  }),
                  jsxs('div', {
                    className: 'hrx-actions',
                    children: [
                      jsx('button', {
                        type: 'button',
                        className: 'hrx-btn hrx-btn-sm',
                        onClick: async () => { await rpc('tree.toggle', { id: r.id, enabled: !r.enabled }); await refresh() },
                        children: r.enabled ? 'Disable' : 'Enable'
                      }),
                      !r.builtin
                        ? jsx('button', {
                            type: 'button',
                            className: 'hrx-btn hrx-btn-sm hrx-btn-danger',
                            onClick: async () => { await rpc('tree.delete', { id: r.id }); await refresh() },
                            children: 'Delete'
                          })
                        : null
                    ]
                  })
                ]
              }, r.id)
            )
          })
        : null,

      tab === 'activity'
        ? !audit.length
          ? jsx('div', { className: 'hrx-empty', children: 'No reflex activity recorded yet.' })
          : jsx('div', {
              className: 'hrx-list',
              children: audit.map(a =>
                jsxs('div', {
                  className: 'hrx-card',
                  children: [
                    jsxs('div', {
                      className: 'hrx-tx',
                      children: [
                        jsxs('div', {
                          className: 'hrx-t1',
                          children: [
                            jsx('span', {
                              className: `hrx-tag ${a.kind === 'skip' ? 'hrx-tag-skip' : a.kind === 'blocked' ? 'hrx-tag-blocked' : a.kind === 'wake' ? 'hrx-tag-wake' : ''}`,
                              children: a.kind
                            }),
                            jsx('span', { children: a.summary })
                          ]
                        }),
                        a.detail ? jsx('div', { className: 'hrx-t2', children: a.detail }) : null
                      ]
                    }),
                    jsx('span', { className: 'hrx-sub', children: relTime(a.at) })
                  ]
                }, a.id)
              )
            })
        : null
    ]
  })
}

function openReflexWorkspace() {
  if (typeof host?.openWorkspace === 'function') {
    host.openWorkspace(`${ID}:board`, {
      title: 'Reflex',
      render: () => jsx(ReflexWorkspace, {})
    })
  }
}

export default {
  id: ID,
  name: 'Hermes Reflex',
  register(ctx) {
    ensureStyles()
    const cleanups = []
    if (ctx?.register && PALETTE_AREA) {
      const undo = ctx.register({
        id: 'hermes-reflex-open',
        area: PALETTE_AREA,
        data: {
          id: 'hermes-reflex-open',
          label: 'Reflex: Open Autonomy & Intentions',
          keywords: ['reflex', 'autonomy', 'intentions', 'behavior tree', 'proactive'],
          run: openReflexWorkspace
        }
      })
      if (typeof undo === 'function') cleanups.push(undo)
    }
    const onEv = () => openReflexWorkspace()
    window.addEventListener('hermes-reflex:open', onEv)
    cleanups.push(() => window.removeEventListener('hermes-reflex:open', onEv))
    return () => {
      for (const fn of cleanups) { try { fn() } catch {} }
    }
  }
}
