import { useState } from 'react'
import { ArrowRight, Sparkles, Eye, EyeOff, Soup } from 'lucide-react'
import { client, problem, readable, type Profile } from './api'

export function Brand() {
  return (
    <div className="brand">
      <span>
        <Soup size={27} />
      </span>
      Twiggy <em>Genie</em>
    </div>
  )
}

export function Preferences({ profile: p }: { profile?: Profile }) {
  const pin = p?.address?.match(/ \[geo:([-\d.]+),([-\d.]+)\]$/)
  const [lat, setLat] = useState(pin?.[1] ?? '')
  const [lng, setLng] = useState(pin?.[2] ?? '')
  function clearPin() {
    setLat('')
    setLng('')
  }
  return (
    <>
      <div className="pair">
        <label>
          City
          <select name="city" defaultValue={p?.city} onChange={clearPin}>
            {['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'].map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </label>
        <label>
          Budget (₹)
          <input
            name="budget"
            type="number"
            min="0"
            max="2147483647"
            required
            defaultValue={p?.budget ?? 500}
          />
        </label>
      </div>
      <label>
        Delivery address
        <input
          name="address"
          autoComplete="street-address"
          required
          maxLength={lat || lng ? 460 : 500}
          pattern="(?!.*\[geo:).*"
          defaultValue={p?.address?.slice(0, pin?.index) ?? ''}
          onChange={clearPin}
        />
      </label>
      <div className="pair">
        <label>Latitude
          <input name="lat" type="number" min="-90" max="90" step="any" required={!!lng}
            value={lat} onChange={e => setLat(e.target.value)} />
        </label>
        <label>Longitude
          <input name="lng" type="number" min="-180" max="180" step="any" required={!!lat}
            value={lng} onChange={e => setLng(e.target.value)} />
        </label>
      </div>
      <small>Optional delivery pin. Without both coordinates, ETA uses a city estimate.
        Changing the address or city clears the pin.</small>
      <label>
        Diet
        <select required name="diet" defaultValue={p?.diet ?? ''}>
          <option value="" disabled>
            Choose your diet
          </option>
          <option value="veg">Vegetarian</option>
          <option value="nonveg">Non-vegetarian</option>
          <option value="eggetarian">Eggetarian</option>
          <option value="jain">Jain</option>
        </select>
      </label>
      <fieldset>
        <legend>Allergens to avoid</legend>
        {['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish'].map((a) => (
          <label key={a}>
            <input
              type="checkbox"
              name="allergens"
              value={a}
              defaultChecked={p?.allergens.includes(a)}
            />
            {readable(a)}
          </label>
        ))}
      </fieldset>
    </>
  )
}
export function preferences(data: FormData): Profile {
  const pin = data.get('lat') && data.get('lng')
    ? ' [geo:' + Number(data.get('lat')).toFixed(7) + ',' + Number(data.get('lng')).toFixed(7) + ']'
    : ''
  return {
    city: String(data.get('city')),
    diet: String(data.get('diet')),
    budget: Number(data.get('budget')),
    address: String(data.get('address')).trim() + pin,
    allergens: data.getAll('allergens').map(String),
  }
}
export function Account({ login, notice }: { login: (token: string) => void; notice: string }) {
  const [signup, mode] = useState(false),
    [show, reveal] = useState(false)
  const [busy, setBusy] = useState(false),
    [error, fail] = useState(notice)
  return (
    <main className="auth">
      <div className="entry">
        <Brand />
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            const data = new FormData(e.currentTarget)
            fail('')
            setBusy(true)
            try {
              const response = await client('', () => {}).auth(signup ? 'signup' : 'login', {
                email: data.get('email'),
                password: data.get('password'),
                ...(signup ? preferences(data) : {}),
              })
              login(response.token)
            } catch (err) {
              fail(problem(err))
            } finally {
              setBusy(false)
            }
          }}
        >
          <div>
            <h1>{signup ? 'Create your account' : 'Welcome back'}</h1>
            <p>
              {signup
                ? 'Help Genie find food that fits your preferences.'
                : 'Log in to find your next favourite meal.'}
            </p>
          </div>
          <label>
            Email address
            <input
              required
              type="email"
              name="email"
              autoComplete="email"
              placeholder="you@example.com"
            />
          </label>
          <label>
            Password
            <span className="password">
              <input
                required
                type={show ? 'text' : 'password'}
                name="password"
                minLength={signup ? 8 : 1}
                placeholder={signup ? 'At least 8 characters' : 'Enter your password'}
                autoComplete={signup ? 'new-password' : 'current-password'}
              />
              <button
                type="button"
                aria-label={show ? 'Hide password' : 'Show password'}
                onClick={() => reveal(!show)}
              >
                {show ? <EyeOff /> : <Eye />}
              </button>
            </span>
          </label>
          {signup && <Preferences />}
          {error && <div role="alert">{error}</div>}
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : signup ? 'Create account' : 'Log in'} <ArrowRight />
          </button>
          <div className="switch">
            {signup ? 'Already have an account?' : 'New to Twiggy?'}{' '}
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                mode(!signup)
                fail('')
                reveal(false)
              }}
            >
              {signup ? 'Log in' : 'Create account'}
            </button>
          </div>
        </form>
        <small>Simulated orders · No real payments</small>
      </div>
      <section className="photo">
        <span className="sticker">
          <Sparkles /> Meet your food genie
        </span>
        <div>
          Big cravings.
          <br />
          <i>Just ask.</i>
        </div>
      </section>
    </main>
  )
}
