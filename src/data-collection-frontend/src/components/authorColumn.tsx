import type { UserRef } from '../auth'
import type { CustomTableColumn } from './CustomTable'

// Column with the e-mail of who added or owns the row.
export function authorColumn<Row>(
  header: string,
  getAuthor: (row: Row) => UserRef | null | undefined,
  className = 'max-w-[220px] text-[#a8b0c3]',
): CustomTableColumn<Row> {
  return {
    id: 'author',
    header,
    className,
    render: (row) => {
      const author = getAuthor(row)
      return author ? (
        <span className="block overflow-hidden text-ellipsis whitespace-nowrap" title={author.email}>
          {author.email}
        </span>
      ) : (
        <span className="text-[#738099]">Unknown</span>
      )
    },
  }
}
