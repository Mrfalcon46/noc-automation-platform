import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { ConfigWizardPage } from '../pages/ConfigWizardPage'

const mockPreviewDiff = vi.fn()
const mockSubmit = vi.fn()

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: { email: 'eng@noc.local', role: 'engineer' } }),
}))

vi.mock('../api/client', () => ({
  devicesApi: {
    list: vi.fn().mockResolvedValue({
      data: [{ id: 1, hostname: 'sw-huawei-01', ip_address: '192.168.1.20', vendor: 'huawei_vrp', status: 'active' }],
    }),
  },
  templatesApi: {
    list: vi.fn().mockResolvedValue({ data: [] }),
    preview: vi.fn(),
  },
  credentialsApi: {
    list: vi.fn().mockResolvedValue({ data: [] }),
    getDefault: vi.fn().mockResolvedValue({ data: { credential_id: null } }),
  },
  configJobsApi: {
    previewDiff: (...args) => mockPreviewDiff(...args),
    preflight: vi.fn().mockResolvedValue({ data: { all_ready: true, devices: [{ device_id: 1, hostname: 'sw-huawei-01', status: 'ready', detail: 'Ready' }] } }),
    submit: (...args) => mockSubmit(...args),
    get: vi.fn().mockResolvedValue({ data: { job_id: 'j1', status: 'completed', results: [] } }),
    list: vi.fn().mockResolvedValue({ data: [] }),
    rollback: vi.fn(),
  },
}))

describe('<ConfigWizardPage /> — Guided Builder server-side flow', () => {
  beforeEach(() => {
    mockPreviewDiff.mockReset()
    mockSubmit.mockReset()
    vi.spyOn(window, 'alert').mockImplementation(() => {})
  })

  it('calls server-side previewDiff with guided_feature & typed guided_params and omits raw_commands on submit', async () => {
    mockPreviewDiff.mockResolvedValue({
      data: { candidate_config: 'vlan 100\n description DATA_VLAN\n quit\n', diff: '+vlan 100' },
    })
    mockSubmit.mockResolvedValue({
      data: { job_id: 'job-1', status: 'pending', results: [] },
    })

    render(
      <MemoryRouter initialEntries={['/config-wizard?target=1']}>
        <ConfigWizardPage />
      </MemoryRouter>
    )

    // Step 2: click Next: Review Diff Preview
    const nextBtn = await screen.findByRole('button', { name: /next: review diff preview/i })
    fireEvent.click(nextBtn)

    await waitFor(() => {
      expect(mockPreviewDiff).toHaveBeenCalledTimes(1)
    })
    const previewArg = mockPreviewDiff.mock.calls[0][0]
    expect(previewArg.guided_feature).toBe('vlan')
    expect(typeof previewArg.guided_params.vlan_id).toBe('number')
    expect(previewArg.raw_commands).toBeUndefined()

    // Step 3: Commit & Deploy Configuration
    const execBtn = await screen.findByRole('button', { name: /commit & deploy configuration/i })
    fireEvent.click(execBtn)

    await waitFor(() => {
      expect(mockSubmit).toHaveBeenCalledTimes(1)
    })
    const submitArg = mockSubmit.mock.calls[0][0]
    expect(submitArg.guided_feature).toBe('vlan')
    expect(submitArg.raw_commands).toBeNull()
    expect(typeof submitArg.guided_params.vlan_id).toBe('number')
  })

  it('surfaces server 422 validation errors and stays on Step 2 when previewDiff fails', async () => {
    mockPreviewDiff.mockRejectedValue({
      response: {
        status: 422,
        data: { detail: [{ loc: ['body', 'guided_params', 'vlan_id'], msg: 'Input should be <= 4094' }] },
      },
    })

    render(
      <MemoryRouter initialEntries={['/config-wizard?target=1']}>
        <ConfigWizardPage />
      </MemoryRouter>
    )

    const nextBtn = await screen.findByRole('button', { name: /next: review diff preview/i })
    fireEvent.click(nextBtn)

    await waitFor(() => {
      expect(window.alert).toHaveBeenCalledWith(
        expect.stringContaining('vlan_id: Input should be <= 4094')
      )
    })
    // Still on Step 2 (did not advance to Step 3)
    expect(screen.getByRole('button', { name: /next: review diff preview/i })).toBeInTheDocument()
  })
})
