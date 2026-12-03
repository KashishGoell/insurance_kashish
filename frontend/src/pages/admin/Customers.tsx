import { useState } from "react";
import { authApi } from "../../api/services";
import { Badge, Card, Field, Loadable, PageHeader } from "../../components/ui";
import { date } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

export function Customers() {
  const users = useAsync(() => authApi.users());
  const [search, setSearch] = useState("");
  const q = search.trim().toLowerCase();
  return (
    <>
      <PageHeader
        title="Customers"
        actions={
          <Field label="Search">
            <input type="search" placeholder="Name or email" value={search} onChange={(e) => setSearch(e.target.value)} />
          </Field>
        }
      />
      <Card>
        <Loadable state={users} empty={(d) => d.length === 0}>
          {(list) => (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Name</th>
                    <th>Email</th>
                    <th>Role</th>
                    <th>Joined</th>
                  </tr>
                </thead>
                <tbody>
                  {list
                    .filter((u) => !q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q))
                    .map((u) => (
                      <tr key={u.id}>
                        <td>{u.id}</td>
                        <td>{u.name}</td>
                        <td>{u.email}</td>
                        <td><Badge tone={u.role === "admin" ? "info" : "muted"}>{u.role}</Badge></td>
                        <td>{date(u.created_at)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </Loadable>
      </Card>
    </>
  );
}