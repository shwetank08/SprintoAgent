import { Compass } from 'lucide-react';
import { Link } from 'react-router-dom';
import { EmptyState } from '../components/ui';

export function NotFound() {
  return (
    <EmptyState icon={Compass} title="Page not found" action={<Link to="/" className="btn">Go to the Live page</Link>}>
      That address doesn't match any page in the workspace.
    </EmptyState>
  );
}
