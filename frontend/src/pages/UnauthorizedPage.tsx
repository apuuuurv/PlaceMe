import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { getRoleDashboardPath, useAuth } from "@/features/auth/AuthContext";

export function UnauthorizedPage() {
  const { session } = useAuth();
  const homePath = getRoleDashboardPath(session?.active_role);

  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>Access Denied</CardTitle>
          <CardDescription>
            Your active role does not have permission to view this workspace.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild>
            <Link to={homePath}>Return to my workspace</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
