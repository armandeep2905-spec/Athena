import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PageShell from '../components/layout/PageShell';
import Card from '../components/ui/Card';
import Input from '../components/ui/Input';
import Loader from '../components/ui/Loader';
import ErrorState from '../components/ui/ErrorState';
import { useInstitution } from '../context/InstitutionContext';
import { useFetch } from '../hooks/useFetch';
import { getInstitutions } from '../api/institutions';

export default function InstitutionSelectPage() {
  const navigate = useNavigate();
  const { selectInstitution } = useInstitution();
  const { data: institutions, loading, error, execute } = useFetch(getInstitutions);

  const [search, setSearch] = useState('');

  const handleSelect = (inst) => {
    selectInstitution(inst);
    navigate('/register', { state: { institution: inst } });
  };

  const filteredInstitutions = institutions?.filter((inst) =>
    inst.name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <PageShell showBack={true} title="Select Institution">
      <div className="max-w-2xl mx-auto py-8">
        <div className="animate-fade-in space-y-5">
          <div className="pb-3 border-b border-border">
            <h2 className="text-base font-semibold text-on-surface">Select Institutional Campus</h2>
            <p className="text-xs text-secondary mt-0.5">
              Choose your campus to verify your institutional email address via a one-time code
            </p>
          </div>

          <Input
            placeholder="Search by institution name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />

          {loading ? (
            <Loader />
          ) : error ? (
            <ErrorState onRetry={execute} />
          ) : (
            <div className="grid grid-cols-1 gap-3">
              {filteredInstitutions?.map((inst) => {
                const domain = inst.domain || inst.email_domain;
                return (
                  <Card
                    key={inst.id}
                    onClick={() => handleSelect(inst)}
                    className="cursor-pointer hover:border-secondary/40 transition-colors flex items-center justify-between p-4"
                  >
                    <div className="flex items-center gap-3.5">
                      <div className="w-10 h-10 rounded-theme-sm bg-surface-alt border border-border flex items-center justify-center font-mono font-medium text-secondary text-sm">
                        {inst.name.charAt(0)}
                      </div>
                      <div>
                        <h3 className="text-xs font-semibold text-on-surface leading-tight">
                          {inst.name}
                        </h3>
                        {domain && (
                          <p className="text-[11px] font-mono text-muted mt-0.5">
                            @{domain}
                          </p>
                        )}
                      </div>
                    </div>
                    <span className="text-xs font-mono text-primary">Select →</span>
                  </Card>
                );
              })}
              {filteredInstitutions?.length === 0 && (
                <div className="py-8 text-center text-xs text-muted font-mono">
                  No institutions found matching &quot;{search}&quot;.
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </PageShell>
  );
}
