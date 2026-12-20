import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { DiagnosisLoading } from '../../../src/features/assessment/DiagnosisLoading.jsx'
import { FairnessMetrics } from '../../../src/features/assessment/FairnessMetrics.jsx'
import { ReasonList } from '../../../src/features/assessment/ReasonList.jsx'
import { ActionList, CallEmergency, ConflictNotice, LabTable } from '../../../src/features/assessment/ResultDetails.jsx'
import { SubmitSection } from '../../../src/features/assessment/SubmitSection.jsx'
import { UrgencyBannerView } from '../../../src/features/assessment/UrgencyBannerView.jsx'
import { sourceLabel } from '../../../src/features/assessment/reasonSources.js'
import { renderThemed, translations } from '../../render.jsx'

vi.mock('../../../src/features/consent/PatientConsent.jsx', () => ({ PatientConsent: () => <div data-testid="consent-stub" /> }))

const t = translations.en
const hi = translations.hi

describe('the urgency banner', () => {
  it.each([
    ['high', t.urgency_high_label, t.urgency_high_text],
    ['medium', t.urgency_medium_label, t.urgency_medium_text],
    ['low', t.urgency_low_label, t.urgency_low_text],
  ])('says %s in the worker\'s words', (level, label, text) => {
    const { container } = renderThemed(<UrgencyBannerView urgencyLevel={level} t={t} />)
    expect(screen.getByText(label)).toBeInTheDocument()
    expect(container).toHaveTextContent(text)
  })

  it('is in Hindi for a Hindi screen', () => {
    renderThemed(<UrgencyBannerView urgencyLevel="high" t={hi} />)
    expect(screen.getByText(hi.urgency_high_label)).toBeInTheDocument()
  })

  it('says nothing for a level it does not know, rather than "low"', () => {
    const { container } = renderThemed(<UrgencyBannerView urgencyLevel={null} t={t} />)
    expect(container).not.toHaveTextContent(t.urgency_low_label)
  })

  it('interrupts a screen reader for an emergency and only informs it for the rest (FE-05)', () => {
    const { rerender } = renderThemed(<UrgencyBannerView urgencyLevel="high" t={t} />)
    expect(screen.getByRole('alert')).toHaveTextContent(t.urgency_high_label)
    rerender(<UrgencyBannerView urgencyLevel="medium" t={t} />)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('status')).toHaveTextContent(t.urgency_medium_label)
    rerender(<UrgencyBannerView urgencyLevel="low" t={t} />)
    expect(screen.getByRole('status')).toHaveTextContent(t.urgency_low_label)
  })

  it('hides the picture from a screen reader, which hears the label instead', () => {
    const { container } = renderThemed(<UrgencyBannerView urgencyLevel="high" t={t} />)
    expect(container.querySelector('[aria-hidden="true"]')).toHaveTextContent('🚨')
  })

  it('announces nothing for a level it does not know', () => {
    renderThemed(<UrgencyBannerView urgencyLevel={undefined} t={t} />)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByRole('status')).toBeNull()
  })
})

describe('reasons and where they came from', () => {
  it('shows each reason with a chip for each source', () => {
    renderThemed(
      <ReasonList
        t={t}
        title={t.reasons_title}
        reasons={[{ text: 'Potassium 7.1 — critical', sources: ['report:att1:p2'] }, { text: 'Chest pain', sources: ['typed', 'transcript'] }, 'A plain string']}
      />,
    )
    expect(screen.getByText(t.reasons_title)).toBeInTheDocument()
    expect(screen.getAllByTestId('reason-source').map((chip) => chip.textContent)).toEqual([
      t.source_report.replace('{page}', '2'),
      t.source_typed,
      t.source_transcript,
    ])
    expect(screen.getByText(/A plain string/)).toBeInTheDocument()
  })

  it('shows nothing when there are no reasons, and works without a title or with another list element', () => {
    expect(renderThemed(<ReasonList reasons={[]} t={t} />).container).toBeEmptyDOMElement()
    expect(renderThemed(<ReasonList reasons={undefined} t={t} />).container).toBeEmptyDOMElement()
    renderThemed(<ReasonList reasons={['one']} t={t} as="ol" />)
    expect(document.querySelector('ol')).toBeInTheDocument()
  })

  it('labels every kind of source, and shows an unknown one as it is', () => {
    expect(sourceLabel('report:abc:p3', t)).toBe(t.source_report.replace('{page}', '3'))
    expect(sourceLabel('image:abc', t)).toBe(t.source_picture)
    expect(sourceLabel('dicom:1.2.3', t)).toBe(t.source_picture)
    expect(sourceLabel('typed', t)).toBe(t.source_typed)
    expect(sourceLabel('something_new', t)).toBe('something_new')
  })
})

describe('what to do now', () => {
  it('lists the actions as numbered steps', () => {
    renderThemed(<ActionList actions={['Keep the patient still', 'Call 108']} t={t} />)
    expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Keep the patient still', 'Call 108'])
    expect(renderThemed(<ActionList actions={[]} t={t} />).container).toBeEmptyDOMElement()
  })

  it('offers the call only for a HIGH result, to the number the server gave', () => {
    renderThemed(<CallEmergency urgency="high" numbers={{ ambulance: '112' }} t={t} />)
    expect(screen.getByTestId('call-emergency')).toHaveAttribute('href', 'tel:112')
    renderThemed(<CallEmergency urgency="high" t={t} />)
    expect(screen.getAllByTestId('call-emergency')[1]).toHaveAttribute('href', 'tel:108')
    expect(renderThemed(<CallEmergency urgency="medium" t={t} />).container).toBeEmptyDOMElement()
    expect(renderThemed(<CallEmergency urgency="low" t={t} />).container).toBeEmptyDOMElement()
  })

  it('says which sources disagreed', () => {
    renderThemed(<ConflictNotice t={t} conflicts={[{ kind: 'text_vs_vitals', between: ['typed', 'vitals'], message: 'Words say mild; vitals are critical.' }]} />)
    expect(screen.getByTestId('conflict-notice')).toHaveTextContent('Words say mild; vitals are critical.')
    expect(renderThemed(<ConflictNotice conflicts={[]} t={t} />).container).toBeEmptyDOMElement()
  })
})

describe('the lab table', () => {
  const reports = [
    {
      attachment_id: 'a1',
      summary: { old_result: false },
      results: [
        { key: 'hb', name: 'Haemoglobin', value_text: '13.1', unit: 'g/dL', ref_text: '12-16', flag: 'normal', page: 1 },
        { key: 'k', name: 'Potassium', value_text: '7.1', unit: 'mmol/L', ref_text: '3.5-5.0', flag: 'high', critical: true, page: 1 },
        { key: 'na', name: 'Sodium', value_text: '141', unit: 'mmol/L', flag: null, page: 2 },
        { key: 'glu', name: 'Glucose', value_text: '260', unit: 'mg/dL', flag: 'high', page: 2 },
      ],
    },
  ]

  it('puts critical values first, then abnormal, then unknown, then normal', () => {
    renderThemed(<LabTable reports={reports} t={t} />)
    const rows = document.querySelectorAll('tbody tr')
    expect([...rows].map((row) => row.getAttribute('data-flag'))).toEqual(['critical', 'high', 'unknown', 'normal'])
    expect(rows[0]).toHaveTextContent('Potassium')
    expect(rows[0]).toHaveTextContent('7.1 mmol/L')
  })

  it('never calls a value normal when nobody judged it, and shows a missing range as a dash', () => {
    renderThemed(<LabTable reports={reports} t={t} />)
    const sodium = [...document.querySelectorAll('tbody tr')].find((row) => row.textContent.includes('Sodium'))
    expect(sodium).toHaveAttribute('data-flag', 'unknown')
    expect(sodium).toHaveTextContent('—')
  })

  it('says when a report is old, and shows nothing without results', () => {
    renderThemed(<LabTable t={t} reports={[{ ...reports[0], summary: { old_result: true } }]} />)
    expect(screen.getByText(t.labs_old_report)).toBeInTheDocument()
    expect(renderThemed(<LabTable reports={[{ attachment_id: 'x', results: [] }]} t={t} />).container).toBeEmptyDOMElement()
    expect(renderThemed(<LabTable reports={undefined} t={t} />).container).toBeEmptyDOMElement()
  })
})

describe('the quality figures', () => {
  it('formats the figures and shows "not available" for what is missing', () => {
    renderThemed(
      <FairnessMetrics
        t={t}
        message={{}}
        fairnessMetrics={{ parity_score: 0.9123, parity_threshold: 0.8, fairness_status: 'PASS', group_accuracy: { age: { child: 0.5, adult: null } } }}
      />,
    )
    expect(screen.getByText('PASS')).toBeInTheDocument()
    expect(screen.getByText(/91\.2%/)).toBeInTheDocument()
    expect(screen.getByText(`child: 50.0% | adult: ${t.not_available}`)).toBeInTheDocument()
  })

  it('shows "review" when no status was given, and prefers the figures on the message', () => {
    renderThemed(<FairnessMetrics t={t} fairnessMetrics={{ parity_score: 0.1 }} message={{ fairnessMetrics: { parity_score: 0.2 } }} />)
    expect(screen.getByText(t.fairness_review)).toBeInTheDocument()
    expect(screen.getByText(/20\.0%/)).toBeInTheDocument()
  })
})

describe('the loading overlay', () => {
  it('names the stage and keeps an emergency banner above the spinner', () => {
    renderThemed(<DiagnosisLoading stage="generating" message="Assessing…" banner={<div data-testid="banner" />} t={t} />)
    expect(screen.getByTestId('banner')).toBeInTheDocument()
    expect(screen.getByText('Assessing…')).toBeInTheDocument()
    expect(screen.getByText(t.loading_step_generating)).toBeInTheDocument()
  })
})

describe('the submit section', () => {
  const props = { confirmed: true, consent: {}, emergencyException: false, handleSubmit: vi.fn(), hasFiles: false, isGeneratingDiagnosis: false, isTranscribing: false, t, textInput: 'headache', transcription: '' }

  it('submits once there is confirmed text', () => {
    const handleSubmit = vi.fn()
    renderThemed(<SubmitSection {...props} handleSubmit={handleSubmit} />)
    fireEvent.click(screen.getByRole('button', { name: new RegExp(t.diagnosis_button) }))
    expect(handleSubmit).toHaveBeenCalledTimes(1)
    expect(screen.getByText(t.recommendation_title)).toBeInTheDocument() // text but no files
  })

  it.each([
    ['text not yet confirmed', { confirmed: false }],
    ['nothing entered', { textInput: '', transcription: '' }],
    ['a recording still being transcribed', { isTranscribing: true }],
  ])('cannot be submitted with %s', (_label, change) => {
    renderThemed(<SubmitSection {...props} {...change} />)
    expect(screen.getByRole('button', { name: new RegExp(t.diagnosis_button) })).toBeDisabled()
  })

  it('asks for the transcript to be confirmed, and shows progress while working', () => {
    renderThemed(<SubmitSection {...props} confirmed={false} isGeneratingDiagnosis hasFiles />)
    expect(screen.getByRole('status')).toHaveTextContent(t.transcript_needs_confirm)
    expect(screen.getByRole('button', { name: new RegExp(t.processing) })).toBeDisabled()
    expect(screen.queryByText(t.recommendation_title)).not.toBeInTheDocument()
  })
})
