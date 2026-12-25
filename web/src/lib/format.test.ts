import { describe, expect, it } from 'vitest'
import { fmtArea, fmtCoord, fmtDischarge, fmtDuration, fmtPercent, fmtSigned, lakeLabel } from './format'

describe('format', () => {
  it('formats areas with size-appropriate precision', () => {
    expect(fmtArea(0.0123)).toBe('0.012 km²')
    expect(fmtArea(1.6234)).toBe('1.62 km²')
    expect(fmtArea(null)).toBe('–')
  })

  it('formats signed percentages with a true minus sign', () => {
    expect(fmtPercent(12.4, { signed: true })).toBe('+12%')
    expect(fmtPercent(-3, { signed: true })).toBe('−3%')
    expect(fmtSigned(-0.0123, 3)).toBe('−0.012')
  })

  it('formats durations in minutes and hours', () => {
    expect(fmtDuration(0.4)).toBe('<1 min')
    expect(fmtDuration(45)).toBe('45 min')
    expect(fmtDuration(125)).toBe('2 h 05 min')
    expect(fmtDuration(59.7)).toBe('1 h 00 min')
    expect(fmtDuration(119.7)).toBe('2 h 00 min')
  })

  it('abbreviates large discharges', () => {
    expect(fmtDischarge(850)).toBe('850 m³/s')
    expect(fmtDischarge(4668)).toBe('4.7k m³/s')
  })

  it('formats coordinates with hemispheres', () => {
    expect(fmtCoord(27.9123, 88.1941)).toBe('27.912°N 88.194°E')
  })

  it('labels lakes by name, falling back to the ID', () => {
    expect(lakeLabel({ id: 'G088194E27912N', name: 'South Lhonak' })).toBe('South Lhonak')
    expect(lakeLabel({ id: 'G088194E27912N', name: null })).toBe('G088194E27912N')
  })
})
