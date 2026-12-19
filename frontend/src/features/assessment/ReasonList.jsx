import { sourceLabel } from './reasonSources.js'
import { ReasonItems, ReasonsBox, SourceChip } from './reasons.styles.js'

export function ReasonList({ reasons, t, title, as }) {
  if (!reasons?.length) return null
  const Wrapper = as || ReasonItems
  const items = (
    <Wrapper>
      {reasons.map((reason, index) => {
        const { text, sources = [] } = typeof reason === 'string' ? { text: reason } : reason
        return (
          <li key={`${index}-${text}`}>
            {text}
            {sources.map((source) => (
              <SourceChip key={source} data-testid="reason-source">
                {sourceLabel(source, t)}
              </SourceChip>
            ))}
          </li>
        )
      })}
    </Wrapper>
  )
  return title ? (
    <ReasonsBox>
      <h5>{title}</h5>
      {items}
    </ReasonsBox>
  ) : (
    items
  )
}
