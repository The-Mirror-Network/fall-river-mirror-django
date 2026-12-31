import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

type EmptyStateProps = {
  error?: string | null;
  errorTitle?: string;
};

export function EmptyState({ error, errorTitle }: EmptyStateProps) {
  if (error) {
    return (
      <Alert variant="destructive" className="mb-8 rounded-none">
        <AlertTitle className="font-heading">
          {errorTitle ?? "Couldn’t load articles"}
        </AlertTitle>
        <AlertDescription>{error}</AlertDescription>
      </Alert>
    );
  }

  return (
    <Card className="mb-8 rounded-none bg-muted/40 ring-foreground/10">
      <CardHeader>
        <CardTitle className="nyt-headline-sm font-heading">
          No articles yet
        </CardTitle>
        <CardDescription className="nyt-dek">
          Publish from the pipeline to populate the site.
        </CardDescription>
      </CardHeader>
    </Card>
  );
}
