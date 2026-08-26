import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import App from '../App'

describe('<App /> — NOC console shell (M-11)', () => {
  it('mounts and reaches the auth gate', async () => {
    render(<App />)

    // While the auth probe is in flight the shell shows the loading gate;
    // once it settles it either lands on Login (no token) or the console.
    expect(
      await screen.findByText(/loading noc platform|sign in to console|noc operations center/i)
    ).toBeInTheDocument()
  })
})