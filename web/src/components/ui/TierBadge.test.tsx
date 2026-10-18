import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { TierBadge } from './TierBadge'

describe('TierBadge', () => {
  it('names the tier in text, so colour is never the only cue', () => {
    render(<TierBadge tier="very_high" />)
    expect(screen.getByText('Very high')).toBeInTheDocument()
    expect(screen.getByText('risk')).toHaveClass('sr-only')
  })

  it('uses the short label when compact', () => {
    render(<TierBadge tier="insufficient_data" compact />)
    expect(screen.getByText('No data')).toBeInTheDocument()
  })
})
