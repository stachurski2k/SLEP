import { useMemo, useState } from 'react'
import { toast } from 'sonner'
import { apiErrorMessage, setUserRole } from '../actions'
import { useAuth } from '../auth'
import type { AuthUser, UserRole } from '../auth'
import CustomTable from '../components/CustomTable'
import type { CustomTableColumn } from '../components/CustomTable'
import { fieldControlClass, panelClass } from '../ui/classes'

const USERS_LIMIT = 500

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

// Administrators only: every account and its role. Anyone can create an account; an
// administrator grants the admin role here.
export default function UsersPage() {
  const { user: currentUser } = useAuth()
  const [tableRefreshKey, setTableRefreshKey] = useState(0)
  const [savingUserId, setSavingUserId] = useState<number | null>(null)

  const columns = useMemo<CustomTableColumn<AuthUser>[]>(() => {
    const handleRoleChange = async (user: AuthUser, role: UserRole) => {
      setSavingUserId(user.id)
      try {
        await setUserRole(user.id, role)
        setTableRefreshKey((currentKey) => currentKey + 1)
      } catch (error) {
        toast.error(apiErrorMessage(error, 'Unable to change the role'))
      } finally {
        setSavingUserId(null)
      }
    }

    return [
      {
        id: 'id',
        header: 'ID',
        className: 'w-24 text-[#738099] [font-variant-numeric:tabular-nums]',
        render: (user) => user.id,
      },
      {
        id: 'email',
        header: 'Email',
        className: 'font-semibold text-[#f5f7fb]',
        render: (user) => user.email,
      },
      {
        id: 'role',
        header: 'Role',
        className: 'w-44',
        render: (user) => (
          <select
            className={`${fieldControlClass} py-1`}
            value={user.role}
            // An administrator cannot take the role from themselves (the API refuses it too).
            disabled={user.id === currentUser.id || savingUserId !== null}
            aria-label={`Role of ${user.email}`}
            onClick={(event) => event.stopPropagation()}
            onChange={(event) => void handleRoleChange(user, event.target.value as UserRole)}
          >
            <option value="user">user</option>
            <option value="admin">admin</option>
          </select>
        ),
      },
      {
        id: 'created',
        header: 'Created',
        className: 'text-[#a8b0c3] [font-variant-numeric:tabular-nums]',
        render: (user) => formatDate(user.created_at),
      },
    ]
  }, [currentUser.id, savingUserId])

  return (
    <section className={panelClass}>
      <CustomTable<AuthUser>
        label="users"
        heading="Users"
        columns={columns}
        url={`/api/v1/users/?page=0&limit=${USERS_LIMIT}`}
        getRowKey={(user) => user.id}
        refreshKey={tableRefreshKey}
        emptyDescription="No accounts yet."
      />
    </section>
  )
}
