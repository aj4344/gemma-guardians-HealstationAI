import { useEffect, useState } from 'react'
import { FaFirstAid } from 'react-icons/fa'
import { getFirstAidForCase, getFirstAidLibrary, toFailure } from '../../api/v2.js'
import { AllGuides, DraftNote, FirstAidBox, Guide } from './firstAid.styles.js'

// "While you wait for help" (CASE-05): fixed, offline guidance shown after a HIGH result. Which guides come first
// is decided on the server from what the safety rules recognised; the text is the same for every patient and is
// marked a draft until a clinician is named in the content file.
function GuideBody({ guide, t }) {
  return (
    <>
      <h4>{t.first_aid_do}</h4>
      <ol>
        {guide.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      <h4>{t.first_aid_avoid}</h4>
      <ul>
        {guide.avoid.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </>
  )
}

export function FirstAid({ caseId, language, t, urgencyLevel }) {
  const [library, setLibrary] = useState(null)
  const [suggested, setSuggested] = useState([])
  const [failed, setFailed] = useState(false)
  const high = urgencyLevel === 'high'

  useEffect(() => {
    if (!high || !caseId) {
      setSuggested([])
      return undefined
    }
    let live = true
    setFailed(false)
    Promise.all([
      getFirstAidLibrary(language, t.network_error),
      getFirstAidForCase(caseId, language, t.network_error).catch((failure) => {
        // No assessment yet is not an error to the worker: the full list is still useful.
        if (toFailure(failure, '').code === 'NO_ASSESSMENT') return { suggested: [] }
        throw failure
      }),
    ])
      .then(([loaded, forCase]) => {
        if (!live) return
        setLibrary(loaded)
        setSuggested(forCase.suggested || [])
      })
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [caseId, language, high, t.network_error])

  if (!high) return null
  if (failed || !library) {
    return failed ? (
      <FirstAidBox role="note" data-testid="first-aid">
        <h3>
          <FaFirstAid /> {t.first_aid_title}
        </h3>
        <p>{t.first_aid_error}</p>
      </FirstAidBox>
    ) : null
  }

  const byId = new Map(library.guides.map((guide) => [guide.id, guide]))
  const first = suggested.map((id) => byId.get(id)).filter(Boolean)
  return (
    <FirstAidBox role="note" data-testid="first-aid">
      <h3>
        <FaFirstAid /> {t.first_aid_title}
      </h3>
      {!library.reviewed && <DraftNote data-testid="first-aid-draft">{t.first_aid_draft}</DraftNote>}
      {first.length === 0 && <p data-testid="first-aid-none">{t.first_aid_none}</p>}
      {first.map((guide) => (
        <Guide key={guide.id} open data-testid={`first-aid-${guide.id}`}>
          <summary>{guide.title}</summary>
          <GuideBody guide={guide} t={t} />
        </Guide>
      ))}
      <AllGuides data-testid="first-aid-all">
        <summary>{t.first_aid_all}</summary>
        {library.guides.map((guide) => (
          <Guide key={guide.id}>
            <summary>{guide.title}</summary>
            <GuideBody guide={guide} t={t} />
          </Guide>
        ))}
      </AllGuides>
    </FirstAidBox>
  )
}
