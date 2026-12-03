import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useSearch } from '@tanstack/react-router'
import { LogIn, ShieldCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { apiFetch, ApiError } from '@/api/client'
import type { AuthConfig } from '@/api/types'
import { ME_KEY, useAuth } from '@/auth/AuthProvider'
import { Button } from '@/components/ui/Button'
import { Field, Input } from '@/components/ui/Field'
import { PageLoader } from '@/components/ui/Spinner'
import { InlineError } from '@/components/ui/States'

const SSO_ERRORS: Record<string, string> = {
  sso_failed: 'Single sign-on did not complete. Please try again.',
  not_provisioned: 'Your account is not enabled for this platform. Contact your administrator.',
}

/** Only allow same-app relative redirects (prevents open redirects and redirect loops back to /login). */
export function safeRedirect(value: unknown): string {
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/login')
    ? value
    : '/'
}

export function LoginPage() {
  const { me, loading } = useAuth()
  const search = useSearch({ strict: false }) as { redirect?: string; error?: string }
  const qc = useQueryClient()
  const config = useQuery({ queryKey: ['auth', 'config'], queryFn: () => apiFetch<AuthConfig>('/auth/config') })

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(search.error ? (SSO_ERRORS[search.error] ?? SSO_ERRORS.sso_failed!) : null)

  if (loading || config.isPending) return <PageLoader />
  if (me) return <Navigate to={safeRedirect(search.redirect)} replace />

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    // Read the form itself: browser autofill can fill the fields without a change event reaching React state.
    const form = new FormData(e.currentTarget as HTMLFormElement)
    const emailValue = String(form.get('email') ?? email).trim()
    const passwordValue = String(form.get('password') ?? password)
    if (!emailValue || !passwordValue) {
      setError('Enter your email address and password.')
      return
    }
    setError(null)
    setSubmitting(true)
    try {
      await apiFetch<void>('/auth/login', { method: 'POST', body: { email: emailValue, password: passwordValue }, silent401: true })
      // Refreshing the session makes this page render <Navigate> to the target. A second imperative
      // navigate() here would race with it (it caused a redirect loop), so there is exactly one redirect.
      await qc.invalidateQueries({ queryKey: ME_KEY })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sign-in failed.')
      setSubmitting(false)
    }
  }

  const cfg = config.data
  return (
    <div className="grid min-h-full lg:grid-cols-2">
      <section className="hidden flex-col justify-between bg-gradient-to-br from-sidebar via-[#0b4f6c] to-[#0a7ea4] p-12 text-white lg:flex">
        <div className="text-xl font-extrabold tracking-wider">YOKOGAWA</div>
        <div>
          <p className="mb-4 inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs">
            <ShieldCheck className="h-4 w-4" aria-hidden /> AI-assisted RFP responses, with human approval
          </p>
          <h1 className="text-4xl leading-tight font-bold">
            Respond faster.
            <br />
            Stay compliant.
          </h1>
          <p className="mt-4 max-w-md text-white/80">
            Extract tender requirements, draft cited responses from the RSBM and DES knowledge repositories, and route them
            through review before export.
          </p>
        </div>
        <p className="text-xs text-white/60">Confidential. Authorised Yokogawa users only.</p>
      </section>

      <section className="flex items-center justify-center bg-white p-8">
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-bold text-ink">Welcome back</h2>
          <p className="mt-1 mb-6 text-sm text-muted">Sign in to {cfg?.brandName ?? 'the RFP Platform'}</p>

          <div className="space-y-4">
            <InlineError message={error ?? (config.isError ? 'The server is unavailable.' : null)} />

            {cfg?.oidcEnabled && (
              <Button className="w-full" icon={<LogIn className="h-4 w-4" />} onClick={() => window.location.assign('/api/v1/auth/oidc/login')}>
                Sign in with single sign-on
              </Button>
            )}

            {cfg?.localLoginEnabled && (
              <form onSubmit={onSubmit} className="space-y-4" noValidate>
                {cfg.oidcEnabled && <p className="text-center text-xs text-muted">or use a development account</p>}
                <Field label="Email address" required>
                  {(id, d) => (
                    <Input id={id} aria-describedby={d} type="email" name="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
                  )}
                </Field>
                <Field label="Password" required>
                  {(id, d) => (
                    <Input id={id} aria-describedby={d} type="password" name="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
                  )}
                </Field>
                <Button type="submit" variant={cfg.oidcEnabled ? 'secondary' : 'primary'} className="w-full" loading={submitting}>
                  Sign in
                </Button>
              </form>
            )}

            {cfg && !cfg.oidcEnabled && !cfg.localLoginEnabled && (
              <p className="text-sm text-muted">No sign-in method is configured. Contact your administrator.</p>
            )}
          </div>
        </div>
      </section>
    </div>
  )
}
