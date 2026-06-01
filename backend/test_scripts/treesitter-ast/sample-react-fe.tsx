import React, { useEffect, useState } from "react";

interface User {
  id: number;
  name: string;
  email: string;
}

interface DashboardProps {
  title: string;
}

const formatUserName = (name: string): string => {
  return name.trim().toUpperCase();
};

const calculateTotalUsers = (users: User[]): number => {
  return users.length;
};

export default function UserDashboard({
  title,
}: DashboardProps) {
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [searchText, setSearchText] = useState<string>("");

  useEffect(() => {
    loadUsers();
  }, []);

  const loadUsers = async (): Promise<void> => {
    setLoading(true);

    try {
      const mockUsers: User[] = [
        {
          id: 1,
          name: "John Doe",
          email: "john@example.com",
        },
        {
          id: 2,
          name: "Jane Smith",
          email: "jane@example.com",
        },
        {
          id: 3,
          name: "Alex Brown",
          email: "alex@example.com",
        },
      ];

      await new Promise((resolve) =>
        setTimeout(resolve, 500)
      );

      setUsers(mockUsers);
    } catch (error) {
      console.error("Failed to load users", error);
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteUser = (
    userId: number
  ): void => {
    setUsers((prevUsers) =>
      prevUsers.filter(
        (user) => user.id !== userId
      )
    );
  };

  const handleSearchChange = (
    event: React.ChangeEvent<HTMLInputElement>
  ): void => {
    setSearchText(event.target.value);
  };

  const filteredUsers = users.filter((user) =>
    user.name
      .toLowerCase()
      .includes(searchText.toLowerCase())
  );

  return (
    <div className="dashboard-container">
      <h1>{title}</h1>

      <div>
        <input
          type="text"
          placeholder="Search users..."
          value={searchText}
          onChange={handleSearchChange}
        />
      </div>

      <p>
        Total Users:{" "}
        {calculateTotalUsers(filteredUsers)}
      </p>

      {loading ? (
        <p>Loading users...</p>
      ) : (
        <ul>
          {filteredUsers.map((user) => (
            <li key={user.id}>
              <strong>
                {formatUserName(user.name)}
              </strong>
              <br />
              <span>{user.email}</span>

              <button
                onClick={() =>
                  handleDeleteUser(user.id)
                }
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}