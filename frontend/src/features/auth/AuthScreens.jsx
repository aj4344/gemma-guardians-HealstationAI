import { useState } from 'react'
import { ThemeProvider } from 'styled-components'
import { GlobalStyle } from '../../theme/GlobalStyle.js'
import { Bar, Card, EmergencyLine, Field, Overlay, Problem, Screen, Submit } from './styles.js'

// An emergency never waits for a password: this link works without an account.
const CallEmergency = ({ t }) => <EmergencyLine href="tel:108">{t.auth_emergency_call}</EmergencyLine>

const Failure = ({ failure }) => (failure?.message ? <Problem role="alert">{failure.message}</Problem> : null)

export function SignInScreen({ t, theme, onSubmit, busy, failure, expired }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const submit = async (event) => {
    event.preventDefault()
    if (await onSubmit(username, password)) setPassword('')
  }
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <Screen>
        <Card>
          <h1>{t.auth_signin_title}</h1>
          {expired && !failure && <p role="status">{t.auth_session_ended}</p>}
          <form onSubmit={submit}>
            <Field>
              <label htmlFor="auth-username">{t.auth_username}</label>
              <input id="auth-username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" required />
            </Field>
            <Field>
              <label htmlFor="auth-password">{t.auth_password}</label>
              <input id="auth-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
            </Field>
            <Failure failure={failure} />
            <Submit type="submit" disabled={busy}>{busy ? t.auth_signing_in : t.auth_signin_button}</Submit>
          </form>
          <CallEmergency t={t} />
        </Card>
      </Screen>
    </ThemeProvider>
  )
}

export function LockScreen({ t, theme, onSubmit, busy, failure }) {
  const [pin, setPin] = useState('')
  const submit = async (event) => {
    event.preventDefault()
    if (await onSubmit(pin)) setPin('')
  }
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <Overlay role="dialog" aria-modal="true" aria-labelledby="lock-title">
        <Card>
          <h1 id="lock-title">{t.auth_lock_title}</h1>
          <form onSubmit={submit}>
            <Field>
              <label htmlFor="auth-pin">{t.auth_pin}</label>
              <input id="auth-pin" type="password" inputMode="numeric" pattern="[0-9]*" maxLength={8} value={pin} onChange={(e) => setPin(e.target.value)} autoComplete="off" autoFocus required />
            </Field>
            <Failure failure={failure} />
            <Submit type="submit" disabled={busy}>{t.auth_unlock_button}</Submit>
          </form>
          <CallEmergency t={t} />
        </Card>
      </Overlay>
    </ThemeProvider>
  )
}

// Admin accounts manage people and the audit log; they cannot open patient records (IAM-03).
export function AdminNotice({ t, theme, user, onSignOut }) {
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <Screen>
        <Card>
          <h1>{t.auth_admin_title}</h1>
          <p>{t.auth_signed_in_as.replace('{name}', user?.username ?? '')}</p>
          <p>{t.auth_admin_note}</p>
          <Submit type="button" onClick={onSignOut}>{t.auth_signout}</Submit>
          <CallEmergency t={t} />
        </Card>
      </Screen>
    </ThemeProvider>
  )
}

export function SessionBar({ t, user, pinLock, onSignOut, onLock }) {
  if (pinLock) {
    return (
      <Bar>
        <button type="button" onClick={onLock}>{t.auth_lock_button}</button>
      </Bar>
    )
  }
  if (user?.role === 'local' || !user) return null
  return (
    <Bar>
      <span>{t.auth_signed_in_as.replace('{name}', user.username)}</span>
      <button type="button" onClick={onSignOut}>{t.auth_signout}</button>
    </Bar>
  )
}
