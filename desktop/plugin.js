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
  max-width: 960px; margin: 0 auto;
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
.hrx-title-wrap { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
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
.hrx-select {
  height: 28px; padding: 0 10px; border-radius: 8px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-well, #0d0d0f); color: var(--mg-text, #f3f3f4);
  font-family: inherit; font-size: 12px; font-weight: 500; outline: none;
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
.hrx-t1 { display: flex; align-items: center; gap: 7px; font-size: 13px; font-weight: 500; flex-wrap: wrap; }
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
.hrx-tag-check { color: #7db4ff; background: rgba(125,180,255,.15); }
.hrx-tag-coalesce { color: #c79bff; background: rgba(199,155,255,.15); }
.hrx-actions { display: inline-flex; align-items: center; gap: 6px; flex: none; }
.hrx-form {
  display: flex; flex-direction: column; gap: 9px;
  padding: 13px; margin-bottom: 12px; border-radius: 11px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-raised, #18181b);
}
.hrx-panel {
  display: flex; flex-direction: column; gap: 8px;
  padding: 12px 13px; margin-bottom: 12px; border-radius: 11px;
  border: 1px solid var(--mg-hairline, rgba(255,255,255,.08));
  background: var(--mg-well, #0d0d0f);
}
.hrx-panel-head {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  font-size: 12px; font-weight: 600; color: var(--mg-text-2, #b4b4ba);
}
.hrx-form-row { display: flex; gap: 8px; flex-wrap: wrap; }
.hrx-in {
  flex: 1 1 160px; height: 32px; padding: 0 10px; border-radius: 8px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-well, #0d0d0f); color: var(--mg-text, #f3f3f4);
  font-family: inherit; font-size: 12.5px; outline: none; box-sizing: border-box;
}
.hrx-ta {
  width: 100%; min-height: 70px; padding: 8px 10px; border-radius: 8px;
  border: 1px solid var(--mg-hairline-strong, rgba(255,255,255,.14));
  background: var(--mg-well, #0d0d0f); color: var(--mg-text, #f3f3f4);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px; line-height: 1.45; resize: vertical; outline: none; box-sizing: border-box;
}
.hrx-field-lbl {
  display: flex; flex-direction: column; gap: 4px; flex: 1 1 260px;
  font-size: 11.5px; color: var(--mg-text-2, #b4b4ba);
}
.hrx-sim-out {
  font-size: 12px; padding: 8px 10px; border-radius: 8px;
  background: var(--mg-raised, #18181b);
  border: 1px solid var(--mg-hairline, rgba(255,255,255,.08));
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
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
.hrx-filters { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
`

const EMPTY_INT_FORM = {
  goal: '',
  due_in_minutes: '15',
  contains: '',
  repeat_every_minutes: '',
  max_runs: '',
  until_contains: ''
}

const EMPTY_RULE_FORM = {
  id: '',
  name: '',
  priority: '50',
  action: 'ignore',
  source: '',
  contains: '',
  regex: '',
  cooldown_s: '60',
  check_kind: 'http',
  check_target: '',
  check_wake_on: 'change'
}

const AUDIT_KINDS = ['all', 'skip', 'wake', 'blocked', 'check', 'coalesce', 'notify']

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

function rpc(method, params = {}, profileOverride = '') {
  const profile = String(profileOverride || host?.state?.profile?.get?.() || 'default')
  return host.request(`plugin.${ID}.${method}`, { profile, ...params }, 12000)
}

function notify(message, kind = 'success') {
  try { host?.notify?.({ kind, message }) } catch {}
}

function parseLines(raw) {
  return String(raw || '')
    .split(/[\n,]+/)
    .map(s => s.trim())
    .filter(Boolean)
}

function joinLines(arr) {
  return Array.isArray(arr) ? arr.join('\n') : ''
}

function tagClass(kind) {
  if (kind === 'skip' || kind === 'ignore') return 'hrx-tag hrx-tag-skip'
  if (kind === 'blocked') return 'hrx-tag hrx-tag-blocked'
  if (kind === 'wake') return 'hrx-tag hrx-tag-wake'
  if (kind === 'check') return 'hrx-tag hrx-tag-check'
  if (kind === 'coalesce') return 'hrx-tag hrx-tag-coalesce'
  return 'hrx-tag'
}

function ReflexWorkspace({ initialProfile = '', initialTab = 'intentions' }) {
  const defaultProf = String(initialProfile || host?.state?.profile?.get?.() || 'default')
  const [profiles, setProfiles] = useState([{ name: defaultProf, title: defaultProf }])
  const [selectedProfile, setSelectedProfile] = useState(defaultProf)
  const [tab, setTab] = useState(initialTab || 'intentions')
  const [status, setStatus] = useState({
    mode: 'observe',
    rules_enabled: 0,
    rules_total: 0,
    intentions_pending: 0,
    wakeups_last_hour: 0,
    max_wakeups_per_hour: 12,
    suggestions_pending: 0,
    buffered_events: 0
  })
  const [rules, setRules] = useState([])
  const [intentions, setIntentions] = useState([])
  const [audit, setAudit] = useState([])
  const [auditFilter, setAuditFilter] = useState('all')
  const [suggestions, setSuggestions] = useState([])
  const [authForm, setAuthForm] = useState({
    allow_cmd_patterns: '',
    block_cmd_patterns: '',
    allow_tools: '',
    block_tools: ''
  })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [showNewInt, setShowNewInt] = useState(false)
  const [intForm, setIntForm] = useState(EMPTY_INT_FORM)
  const [showNewRule, setShowNewRule] = useState(false)
  const [ruleForm, setRuleForm] = useState(EMPTY_RULE_FORM)
  const [simForm, setSimForm] = useState({ source: 'telegram', event_type: 'message', text: '' })
  const [simResult, setSimResult] = useState(null)

  const loadProfiles = useCallback(async () => {
    try {
      const res = await host.request('profiles.list', { include_sessions: false }, 9000)
      const list = Array.isArray(res?.profiles) ? res.profiles : []
      if (list.length) {
        const mapped = list.map(p => ({
          name: String(p.name || 'default'),
          title: String(p.display_name || p.name || 'default')
        }))
        setProfiles(mapped)
      }
    } catch {
      // single-profile fallback already set
    }
  }, [])

  const refresh = useCallback(async (prof = selectedProfile) => {
    setLoading(true)
    setError('')
    try {
      const [st, tr, ints, aud, sugg, auth] = await Promise.all([
        rpc('status', {}, prof),
        rpc('tree.get', {}, prof),
        rpc('intentions.list', { status: 'all' }, prof),
        rpc('audit.list', { limit: 80 }, prof),
        rpc('suggestions.list', {}, prof).catch(() => ({ suggestions: [] })),
        rpc('authority.get', {}, prof).catch(() => ({ policy: {} }))
      ])
      if (st) setStatus(st)
      setRules(Array.isArray(tr?.rules) ? tr.rules : [])
      setIntentions(Array.isArray(ints?.intentions) ? ints.intentions : [])
      setAudit(Array.isArray(aud?.entries) ? aud.entries : [])
      setSuggestions(Array.isArray(sugg?.suggestions) ? sugg.suggestions : [])
      const pol = auth?.policy || {}
      setAuthForm({
        allow_cmd_patterns: joinLines(pol.allow_cmd_patterns),
        block_cmd_patterns: joinLines(pol.block_cmd_patterns),
        allow_tools: joinLines(pol.allow_tools),
        block_tools: joinLines(pol.block_tools)
      })
    } catch (e) {
      setError(String(e?.message || e || 'hermes-reflex backend is not enabled on this gateway yet.'))
    } finally {
      setLoading(false)
    }
  }, [selectedProfile])

  useEffect(() => {
    ensureStyles()
    void loadProfiles()
  }, [loadProfiles])

  useEffect(() => {
    void refresh(selectedProfile)
  }, [selectedProfile, refresh])

  const setMode = async mode => {
    try {
      const res = await rpc('mode.set', { mode }, selectedProfile)
      if (res) setStatus(res)
      notify(`Reflex (${selectedProfile}): ${mode}`)
    } catch (e) {
      notify(String(e?.message || e || 'Failed to update mode'), 'error')
    }
  }

  const pauseAll = async () => {
    try {
      await Promise.all(profiles.map(p => rpc('mode.set', { mode: 'off' }, p.name).catch(() => null)))
      notify(`Paused Reflex on ${profiles.length} bot(s)`)
      await refresh(selectedProfile)
    } catch (e) {
      notify(String(e?.message || e || 'Pause all failed'), 'error')
    }
  }

  const flushBuffer = async () => {
    try {
      const res = await rpc('coalesce.flush', {}, selectedProfile)
      notify(`Flushed ${res?.flushed_events || 0} buffered event(s)`)
      await refresh(selectedProfile)
    } catch (e) {
      notify(String(e?.message || e || 'Flush failed'), 'error')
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
      const rep = Number(intForm.repeat_every_minutes)
      if (Number.isFinite(rep) && rep > 0) payload.repeat_every_minutes = rep
      const maxR = Number(intForm.max_runs)
      if (Number.isFinite(maxR) && maxR > 0) payload.max_runs = maxR
      if (intForm.until_contains.trim()) payload.until_event = { contains: intForm.until_contains.trim() }
      await rpc('intentions.create', payload, selectedProfile)
      setIntForm(EMPTY_INT_FORM)
      setShowNewInt(false)
      notify('Intention scheduled')
      await refresh(selectedProfile)
    } catch (err) {
      notify(String(err?.message || err || 'Could not create intention'), 'error')
    }
  }

  const openEditRule = rule => {
    const chk = rule.check || {}
    setRuleForm({
      id: rule.id || '',
      name: rule.name || '',
      priority: String(rule.priority ?? 50),
      action: rule.action || 'ignore',
      source: rule.when?.source || '',
      contains: rule.when?.contains || '',
      regex: rule.when?.regex || '',
      cooldown_s: String(rule.cooldown_s ?? 60),
      check_kind: chk.kind || 'http',
      check_target: chk.url || chk.path || chk.cmd || '',
      check_wake_on: chk.wake_on || 'change'
    })
    setShowNewRule(true)
  }

  const saveRule = async e => {
    e.preventDefault()
    if (!ruleForm.name.trim()) return
    try {
      const when = {}
      if (ruleForm.source.trim()) when.source = ruleForm.source.trim()
      if (ruleForm.contains.trim()) when.contains = ruleForm.contains.trim()
      if (ruleForm.regex.trim()) when.regex = ruleForm.regex.trim()
      const payload = {
        name: ruleForm.name.trim(),
        priority: Number(ruleForm.priority) || 50,
        action: ruleForm.action,
        when,
        cooldown_s: Math.max(0, Number(ruleForm.cooldown_s) || 60)
      }
      if (ruleForm.id) payload.id = ruleForm.id
      if (ruleForm.action === 'check' && ruleForm.check_target.trim()) {
        const key = ruleForm.check_kind === 'http' ? 'url' : ruleForm.check_kind === 'file' ? 'path' : 'cmd'
        payload.check = {
          kind: ruleForm.check_kind,
          [key]: ruleForm.check_target.trim(),
          wake_on: ruleForm.check_wake_on || 'change'
        }
      }
      await rpc('tree.upsert', payload, selectedProfile)
      setRuleForm(EMPTY_RULE_FORM)
      setShowNewRule(false)
      notify(ruleForm.id ? 'Reflex rule updated' : 'Reflex rule saved')
      await refresh(selectedProfile)
    } catch (err) {
      notify(String(err?.message || err || 'Could not save rule'), 'error')
    }
  }

  const runSimulate = async e => {
    e.preventDefault()
    try {
      const res = await rpc('tree.simulate', simForm, selectedProfile)
      setSimResult(res)
    } catch (err) {
      notify(String(err?.message || err || 'Simulation failed'), 'error')
    }
  }

  const saveAuthority = async e => {
    e.preventDefault()
    try {
      await rpc('authority.set', {
        allow_cmd_patterns: parseLines(authForm.allow_cmd_patterns),
        block_cmd_patterns: parseLines(authForm.block_cmd_patterns),
        allow_tools: parseLines(authForm.allow_tools),
        block_tools: parseLines(authForm.block_tools)
      }, selectedProfile)
      notify(`Authority policy saved for ${selectedProfile}`)
      await refresh(selectedProfile)
    } catch (err) {
      notify(String(err?.message || err || 'Could not save authority policy'), 'error')
    }
  }

  const filteredAudit = auditFilter === 'all' ? audit : audit.filter(a => a.kind === auditFilter)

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
              profiles.length > 1
                ? jsx('select', {
                    className: 'hrx-select',
                    'aria-label': 'Select bot profile',
                    value: selectedProfile,
                    onChange: e => setSelectedProfile(e.target.value),
                    children: profiles.map(p => jsx('option', { value: p.name, children: p.title }, p.name))
                  })
                : null,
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
              status.buffered_events > 0
                ? jsx('button', {
                    type: 'button',
                    className: 'hrx-btn',
                    onClick: () => void flushBuffer(),
                    children: `Flush (${status.buffered_events})`
                  })
                : null,
              profiles.length > 1
                ? jsx('button', {
                    type: 'button',
                    className: 'hrx-btn hrx-btn-danger',
                    onClick: () => void pauseAll(),
                    children: 'Pause all'
                  })
                : null,
              jsx('button', {
                type: 'button',
                className: 'hrx-btn',
                disabled: loading,
                onClick: () => void refresh(selectedProfile),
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
              ['tree', `Reflex Tree (${rules.length})${suggestions.length ? ` · ${suggestions.length}` : ''}`],
              ['authority', 'Authority'],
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
              ? jsxs('div', {
                  className: 'hrx-actions',
                  children: [
                    jsx('button', {
                      type: 'button',
                      className: 'hrx-btn',
                      onClick: async () => {
                        const res = await rpc('suggestions.generate', {}, selectedProfile)
                        notify(`Scan complete (${res?.created || 0} new suggestion(s))`)
                        await refresh(selectedProfile)
                      },
                      children: 'Scan audit'
                    }),
                    jsx('button', {
                      type: 'button',
                      className: 'hrx-btn hrx-btn-pri',
                      onClick: () => {
                        if (showNewRule) {
                          setShowNewRule(false)
                          setRuleForm(EMPTY_RULE_FORM)
                        } else {
                          setRuleForm(EMPTY_RULE_FORM)
                          setShowNewRule(true)
                        }
                      },
                      children: showNewRule ? 'Close' : '+ Rule'
                    })
                  ]
                })
              : null
        ]
      }),

      // ── Intentions Form ──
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
                    style: { flex: '0 0 105px' },
                    type: 'number',
                    min: 1,
                    placeholder: 'Due (min)',
                    value: intForm.due_in_minutes,
                    onChange: e => setIntForm(f => ({ ...f, due_in_minutes: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 1 180px' },
                    placeholder: 'Or event contains…',
                    value: intForm.contains,
                    onChange: e => setIntForm(f => ({ ...f, contains: e.target.value }))
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 0 140px' },
                    type: 'number',
                    min: 1,
                    placeholder: 'Repeat every (min)',
                    value: intForm.repeat_every_minutes,
                    onChange: e => setIntForm(f => ({ ...f, repeat_every_minutes: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 0 110px' },
                    type: 'number',
                    min: 1,
                    placeholder: 'Max runs',
                    value: intForm.max_runs,
                    onChange: e => setIntForm(f => ({ ...f, max_runs: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    placeholder: 'Stop when event contains… (optional)',
                    value: intForm.until_contains,
                    onChange: e => setIntForm(f => ({ ...f, until_contains: e.target.value }))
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

      // ── Rule Create / Edit Form ──
      tab === 'tree' && showNewRule
        ? jsxs('form', {
            className: 'hrx-form',
            onSubmit: saveRule,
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
                    style: { flex: '0 0 155px' },
                    value: ruleForm.action,
                    onChange: e => setRuleForm(f => ({ ...f, action: e.target.value })),
                    children: [
                      jsx('option', { value: 'ignore', children: 'Ignore (0 token)' }),
                      jsx('option', { value: 'notify', children: 'Notify only' }),
                      jsx('option', { value: 'annotate', children: 'Annotate' }),
                      jsx('option', { value: 'coalesce', children: 'Coalesce (digest)' }),
                      jsx('option', { value: 'check', children: 'Check (0-tok probe)' }),
                      jsx('option', { value: 'wake', children: 'Wake LLM' })
                    ]
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 0 90px' },
                    type: 'number',
                    min: 1,
                    max: 999,
                    placeholder: 'Priority',
                    value: ruleForm.priority,
                    onChange: e => setRuleForm(f => ({ ...f, priority: e.target.value }))
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsx('input', {
                    className: 'hrx-in',
                    placeholder: 'Source (telegram, webhook, tool, room…)',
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
                    placeholder: 'Regex (optional)',
                    value: ruleForm.regex,
                    onChange: e => setRuleForm(f => ({ ...f, regex: e.target.value }))
                  }),
                  jsx('input', {
                    className: 'hrx-in',
                    style: { flex: '0 0 105px' },
                    type: 'number',
                    min: 0,
                    placeholder: 'Cooldown (s)',
                    value: ruleForm.cooldown_s,
                    onChange: e => setRuleForm(f => ({ ...f, cooldown_s: e.target.value }))
                  })
                ]
              }),
              ruleForm.action === 'check'
                ? jsxs('div', {
                    className: 'hrx-form-row',
                    children: [
                      jsxs('select', {
                        className: 'hrx-in',
                        style: { flex: '0 0 110px' },
                        value: ruleForm.check_kind,
                        onChange: e => setRuleForm(f => ({ ...f, check_kind: e.target.value })),
                        children: [
                          jsx('option', { value: 'http', children: 'HTTP GET' }),
                          jsx('option', { value: 'file', children: 'File hash' }),
                          jsx('option', { value: 'cmd', children: 'Read-only cmd' })
                        ]
                      }),
                      jsx('input', {
                        className: 'hrx-in',
                        placeholder: ruleForm.check_kind === 'http'
                          ? 'https://example.com/health'
                          : ruleForm.check_kind === 'file'
                            ? '/path/to/file'
                            : 'git status --short',
                        value: ruleForm.check_target,
                        onChange: e => setRuleForm(f => ({ ...f, check_target: e.target.value }))
                      }),
                      jsxs('select', {
                        className: 'hrx-in',
                        style: { flex: '0 0 130px' },
                        value: ruleForm.check_wake_on,
                        onChange: e => setRuleForm(f => ({ ...f, check_wake_on: e.target.value })),
                        children: [
                          jsx('option', { value: 'change', children: 'Wake on change' }),
                          jsx('option', { value: 'error', children: 'Wake on error' }),
                          jsx('option', { value: 'always', children: 'Always wake' })
                        ]
                      })
                    ]
                  })
                : null,
              jsxs('div', {
                className: 'hrx-actions',
                style: { justifyContent: 'flex-end' },
                children: [
                  jsx('button', { type: 'submit', className: 'hrx-btn hrx-btn-pri', children: ruleForm.id ? 'Update rule' : 'Save rule' })
                ]
              })
            ]
          })
        : null,

      // ── Intentions Tab ──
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
                            jsx('span', { className: 'hrx-tag', children: it.status }),
                            it.repeat_every_minutes
                              ? jsx('span', {
                                  className: 'hrx-tag hrx-tag-check',
                                  children: `every ${it.repeat_every_minutes}m · ${it.run_count || 0}${it.max_runs ? `/${it.max_runs}` : ''}`
                                })
                              : null
                          ]
                        }),
                        jsx('div', {
                          className: 'hrx-t2',
                          children: [
                            it.due_at ? relTime(it.due_at) : null,
                            it.on_event ? `on_event: ${JSON.stringify(it.on_event)}` : null,
                            it.until_event ? `until: ${JSON.stringify(it.until_event)}` : null,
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
                              onClick: async () => { await rpc('intentions.trigger', { id: it.id }, selectedProfile); await refresh(selectedProfile) },
                              children: 'Run now'
                            }),
                            jsx('button', {
                              type: 'button',
                              className: 'hrx-btn hrx-btn-sm hrx-btn-danger',
                              onClick: async () => { await rpc('intentions.cancel', { id: it.id }, selectedProfile); await refresh(selectedProfile) },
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

      // ── Reflex Tree Tab ──
      tab === 'tree'
        ? jsxs('div', {
            children: [
              // Pending Suggestions Banner
              suggestions.length
                ? jsxs('div', {
                    className: 'hrx-panel',
                    children: [
                      jsx('div', {
                        className: 'hrx-panel-head',
                        children: `Suggested rules from recent audit (${suggestions.length}) — never auto-enabled`
                      }),
                      suggestions.map(s =>
                        jsxs('div', {
                          className: 'hrx-card',
                          children: [
                            jsxs('div', {
                              className: 'hrx-tx',
                              children: [
                                jsxs('div', {
                                  className: 'hrx-t1',
                                  children: [
                                    jsx('span', { children: s.rule?.name || 'Suggested rule' }),
                                    jsx('span', { className: tagClass(s.rule?.action), children: s.rule?.action || 'ignore' })
                                  ]
                                }),
                                jsx('div', { className: 'hrx-t2', children: s.rationale })
                              ]
                            }),
                            jsxs('div', {
                              className: 'hrx-actions',
                              children: [
                                jsx('button', {
                                  type: 'button',
                                  className: 'hrx-btn hrx-btn-sm hrx-btn-pri',
                                  onClick: async () => {
                                    await rpc('suggestions.approve', { id: s.id }, selectedProfile)
                                    notify('Suggestion approved and added to tree')
                                    await refresh(selectedProfile)
                                  },
                                  children: 'Approve'
                                }),
                                jsx('button', {
                                  type: 'button',
                                  className: 'hrx-btn hrx-btn-sm',
                                  onClick: async () => {
                                    await rpc('suggestions.dismiss', { id: s.id }, selectedProfile)
                                    await refresh(selectedProfile)
                                  },
                                  children: 'Dismiss'
                                })
                              ]
                            })
                          ]
                        }, s.id)
                      )
                    ]
                  })
                : null,

              // 0-Token Dry-Run Simulator
              jsxs('form', {
                className: 'hrx-panel',
                onSubmit: runSimulate,
                children: [
                  jsx('div', { className: 'hrx-panel-head', children: 'Dry-run simulator (0 token, no side effects)' }),
                  jsxs('div', {
                    className: 'hrx-form-row',
                    children: [
                      jsx('input', {
                        className: 'hrx-in',
                        style: { flex: '0 0 120px' },
                        placeholder: 'Source',
                        value: simForm.source,
                        onChange: e => setSimForm(f => ({ ...f, source: e.target.value }))
                      }),
                      jsx('input', {
                        className: 'hrx-in',
                        style: { flex: '0 0 130px' },
                        placeholder: 'Event type',
                        value: simForm.event_type,
                        onChange: e => setSimForm(f => ({ ...f, event_type: e.target.value }))
                      }),
                      jsx('input', {
                        className: 'hrx-in',
                        placeholder: 'Sample event text to test against rules & intentions…',
                        value: simForm.text,
                        onChange: e => setSimForm(f => ({ ...f, text: e.target.value }))
                      }),
                      jsx('button', { type: 'submit', className: 'hrx-btn', children: 'Simulate' })
                    ]
                  }),
                  simResult
                    ? jsxs('div', {
                        className: 'hrx-sim-out',
                        children: [
                          jsx('span', { className: tagClass(simResult.action), children: simResult.action || 'pass' }),
                          jsx('span', { children: simResult.rule_name ? `Matched: ${simResult.rule_name}` : simResult.reason || 'No rule matched' }),
                          simResult.matched_intentions?.length
                            ? jsx('span', { className: 'hrx-tag hrx-tag-wake', children: `${simResult.matched_intentions.length} intention(s) would fire` })
                            : null
                        ]
                      })
                    : null
                ]
              }),

              // Rule List
              jsx('div', {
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
                              jsx('span', { className: tagClass(r.action), children: r.action }),
                              r.builtin ? jsx('span', { className: 'hrx-tag', children: 'built-in' }) : null
                            ]
                          }),
                          jsx('div', {
                            className: 'hrx-t2',
                            children: `P${r.priority} · cooldown ${r.cooldown_s}s · ${r.hit_count || 0} hits · ${JSON.stringify(r.when || {})}${r.check ? ` · check:${r.check.kind}` : ''}`
                          })
                        ]
                      }),
                      jsxs('div', {
                        className: 'hrx-actions',
                        children: [
                          r.action === 'check' && r.check
                            ? jsx('button', {
                                type: 'button',
                                className: 'hrx-btn hrx-btn-sm',
                                onClick: async () => {
                                  const res = await rpc('checks.run', { rule_id: r.id, check: r.check }, selectedProfile)
                                  notify(`Check ${res?.ok ? 'OK' : 'ERR'}: ${res?.summary || ''} (wake=${res?.should_wake ? 'yes' : 'no'})`, res?.ok ? 'success' : 'error')
                                },
                                children: 'Test'
                              })
                            : null,
                          jsx('button', {
                            type: 'button',
                            className: 'hrx-btn hrx-btn-sm',
                            onClick: () => openEditRule(r),
                            children: 'Edit'
                          }),
                          jsx('button', {
                            type: 'button',
                            className: 'hrx-btn hrx-btn-sm',
                            onClick: async () => { await rpc('tree.toggle', { id: r.id, enabled: !r.enabled }, selectedProfile); await refresh(selectedProfile) },
                            children: r.enabled ? 'Disable' : 'Enable'
                          }),
                          !r.builtin
                            ? jsx('button', {
                                type: 'button',
                                className: 'hrx-btn hrx-btn-sm hrx-btn-danger',
                                onClick: async () => { await rpc('tree.delete', { id: r.id }, selectedProfile); await refresh(selectedProfile) },
                                children: 'Delete'
                              })
                            : null
                        ]
                      })
                    ]
                  }, r.id)
                )
              })
            ]
          })
        : null,

      // ── Authority Tab ──
      tab === 'authority'
        ? jsxs('form', {
            className: 'hrx-form',
            onSubmit: saveAuthority,
            children: [
              jsx('div', {
                className: 'hrx-sub',
                children: `Per-bot proactive authority overrides for "${selectedProfile}". Explicit blocks win first, then explicit allows, then built-in hard boundaries (destructive rm/dd/mkfs, git push --force/main, chmod 777, shutdown, send_email, transfer_funds…).`
              }),
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsxs('label', {
                    className: 'hrx-field-lbl',
                    children: [
                      'Allow command regexes (one per line)',
                      jsx('textarea', {
                        className: 'hrx-ta',
                        placeholder: '^git\\s+push\\s+origin\\s+dev/',
                        value: authForm.allow_cmd_patterns,
                        onChange: e => setAuthForm(f => ({ ...f, allow_cmd_patterns: e.target.value }))
                      })
                    ]
                  }),
                  jsxs('label', {
                    className: 'hrx-field-lbl',
                    children: [
                      'Block command regexes (one per line)',
                      jsx('textarea', {
                        className: 'hrx-ta',
                        placeholder: '\\bdeploy-prod\\b',
                        value: authForm.block_cmd_patterns,
                        onChange: e => setAuthForm(f => ({ ...f, block_cmd_patterns: e.target.value }))
                      })
                    ]
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-form-row',
                children: [
                  jsxs('label', {
                    className: 'hrx-field-lbl',
                    children: [
                      'Allow tools during proactive wakeups',
                      jsx('textarea', {
                        className: 'hrx-ta',
                        placeholder: 'send_message',
                        value: authForm.allow_tools,
                        onChange: e => setAuthForm(f => ({ ...f, allow_tools: e.target.value }))
                      })
                    ]
                  }),
                  jsxs('label', {
                    className: 'hrx-field-lbl',
                    children: [
                      'Block tools during proactive wakeups',
                      jsx('textarea', {
                        className: 'hrx-ta',
                        placeholder: 'browser_click',
                        value: authForm.block_tools,
                        onChange: e => setAuthForm(f => ({ ...f, block_tools: e.target.value }))
                      })
                    ]
                  })
                ]
              }),
              jsxs('div', {
                className: 'hrx-actions',
                style: { justifyContent: 'flex-end' },
                children: [
                  jsx('button', { type: 'submit', className: 'hrx-btn hrx-btn-pri', children: 'Save authority policy' })
                ]
              })
            ]
          })
        : null,

      // ── Activity Tab ──
      tab === 'activity'
        ? jsxs('div', {
            children: [
              jsx('div', {
                className: 'hrx-filters',
                children: AUDIT_KINDS.map(k =>
                  jsx('button', {
                    type: 'button',
                    className: 'hrx-btn hrx-btn-sm',
                    style: auditFilter === k ? { background: 'var(--mg-raised-2, #232327)', color: 'var(--mg-text, #f3f3f4)' } : undefined,
                    onClick: () => setAuditFilter(k),
                    children: k === 'all' ? `All (${audit.length})` : k
                  }, k)
                )
              }),
              !filteredAudit.length
                ? jsx('div', { className: 'hrx-empty', children: 'No matching reflex activity recorded yet.' })
                : jsx('div', {
                    className: 'hrx-list',
                    children: filteredAudit.map(a =>
                      jsxs('div', {
                        className: 'hrx-card',
                        children: [
                          jsxs('div', {
                            className: 'hrx-tx',
                            children: [
                              jsxs('div', {
                                className: 'hrx-t1',
                                children: [
                                  jsx('span', { className: tagClass(a.kind), children: a.kind }),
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
            ]
          })
        : null
    ]
  })
}

function openReflexWorkspace(detail = {}) {
  if (typeof host?.openWorkspace === 'function') {
    host.openWorkspace(`${ID}:board`, {
      title: 'Reflex',
      render: () => jsx(ReflexWorkspace, {
        initialProfile: detail?.profile || '',
        initialTab: detail?.tab || 'intentions'
      })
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
          keywords: ['reflex', 'autonomy', 'intentions', 'behavior tree', 'proactive', 'authority'],
          run: () => openReflexWorkspace()
        }
      })
      if (typeof undo === 'function') cleanups.push(undo)
    }
    const onEv = e => openReflexWorkspace(e?.detail || {})
    window.addEventListener('hermes-reflex:open', onEv)
    cleanups.push(() => window.removeEventListener('hermes-reflex:open', onEv))
    return () => {
      for (const fn of cleanups) { try { fn() } catch {} }
    }
  }
}
