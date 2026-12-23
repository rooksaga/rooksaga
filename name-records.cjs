'use strict'

// Project normalized provider rows into display evidence before storage or logging.
// Only address and alias targets are displayable. Never copy provider metadata.
function displayRecords(rows) {
  if (!Array.isArray(rows)) throw new TypeError('Expected a list of name records.')
  return rows.map(row => {
    const { name, type, ttl, value } = row ?? {}
    if (typeof name !== 'string' || !name.trim() ||
        typeof type !== 'string' || !/^[a-z][a-z0-9-]*$/i.test(type.trim()) ||
        !Number.isSafeInteger(ttl) || ttl < 0) {
      throw new TypeError('A name record is incomplete.')
    }
    const record = { name, type: type.trim().toUpperCase(), ttl }
    if (['A', 'AAAA', 'CNAME'].includes(record.type)) {
      if (typeof value !== 'string' || !value.trim()) {
        throw new TypeError('A name record is missing its target.')
      }
      record.value = value
    }
    return record
  })
}

module.exports = { displayRecords }
