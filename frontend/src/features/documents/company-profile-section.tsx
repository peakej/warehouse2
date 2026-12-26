import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Panel, PanelBody, PanelHead } from "@/components/ui/panel";
import { useToast } from "@/components/ui/toast";
import { apiErrorMessage, companyLogoUrl, updateCompanyProfile, uploadCompanyLogo } from "./api";
import { companyProfileQueryOptions, invalidateDocumentQueries } from "./queries";

const TEXT_FIELDS = [
  { key: "company_name", label: "Company name", id: "company-profile-name" },
  { key: "address_line1", label: "Address line 1", id: "company-profile-address1" },
  { key: "address_line2", label: "Address line 2", id: "company-profile-address2" },
  { key: "city", label: "City", id: "company-profile-city" },
  { key: "county", label: "County", id: "company-profile-county" },
  { key: "postcode", label: "Postcode", id: "company-profile-postcode" },
  { key: "vat_registration_number", label: "VAT registration number", id: "company-profile-vat" },
  { key: "phone", label: "Phone", id: "company-profile-phone" },
  { key: "email", label: "Email", id: "company-profile-email" },
] as const;

type ProfileFieldKey = (typeof TEXT_FIELDS)[number]["key"] | "country_code";
type ProfileValues = Record<ProfileFieldKey, string>;

const EMPTY_VALUES: ProfileValues = {
  company_name: "",
  address_line1: "",
  address_line2: "",
  city: "",
  county: "",
  postcode: "",
  country_code: "",
  vat_registration_number: "",
  phone: "",
  email: "",
};

/**
 * Company document profile (DOC-02): postal identity printed on every
 * document plus the single company logo. Partner forms carry the country as
 * a two-letter code input, so this section reuses that pattern rather than
 * inventing a country select.
 */
export function CompanyProfileSection() {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [overrides, setOverrides] = useState<Partial<ProfileValues>>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [logoError, setLogoError] = useState<string | null>(null);

  const profileQuery = useQuery(companyProfileQueryOptions());
  const profile = profileQuery.data?.data;
  const etag = profileQuery.data?.etag ?? (profile ? `"${profile.version}"` : null);

  const valueFor = (key: ProfileFieldKey): string =>
    overrides[key] ?? (profile ? String(profile[key] ?? "") : EMPTY_VALUES[key]);

  const save = useMutation({
    mutationFn: (input: Parameters<typeof updateCompanyProfile>[0]) => {
      if (!etag) {
        throw new Error("The company profile ETag is not available. Reload and try again.");
      }
      return updateCompanyProfile(input, etag);
    },
    onSuccess: (result) => {
      queryClient.setQueryData(["documents", "company-profile"], result);
      setOverrides({});
      setSaveError(null);
      showToast("Company profile saved.");
    },
    onError: (error) => {
      setSaveError(apiErrorMessage(error, "The company profile could not be saved."));
    },
  });

  const uploadLogo = useMutation({
    mutationFn: (file: File) => uploadCompanyLogo(file),
    onSuccess: () => {
      void invalidateDocumentQueries(queryClient);
      setLogoError(null);
      showToast("Company logo updated.");
    },
    onError: (error) => {
      setLogoError(apiErrorMessage(error, "The company logo could not be uploaded."));
    },
  });

  const onSave = () => {
    setSaveError(null);
    save.mutate({
      company_name: valueFor("company_name"),
      address_line1: valueFor("address_line1"),
      address_line2: valueFor("address_line2"),
      city: valueFor("city"),
      county: valueFor("county"),
      postcode: valueFor("postcode"),
      country_code: valueFor("country_code").trim().toUpperCase(),
      vat_registration_number: valueFor("vat_registration_number"),
      phone: valueFor("phone"),
      email: valueFor("email"),
    });
  };

  return (
    <Panel aria-labelledby="company-profile-title">
      <PanelHead title="Company document profile" id="company-profile-title" meta="Printed on documents" />
      <PanelBody>
        {profileQuery.isPending ? (
          <p className="cell-sub">Loading company profile…</p>
        ) : profileQuery.isError ? (
          <div className="error-state" role="alert">
            {apiErrorMessage(profileQuery.error, "The company profile could not be loaded.")}
            <div className="form-actions">
              <Button onClick={() => void profileQuery.refetch()}>Retry</Button>
            </div>
          </div>
        ) : (
          <>
            {saveError ? (
              <div className="error-state" role="alert">
                {saveError}
              </div>
            ) : null}
            <div className="form-grid">
              {TEXT_FIELDS.map((field) => (
                <Field key={field.key} label={field.label} htmlFor={field.id}>
                  <Input
                    id={field.id}
                    aria-label={field.label}
                    autoComplete="off"
                    value={valueFor(field.key)}
                    onChange={(event) =>
                      setOverrides((current) => ({ ...current, [field.key]: event.target.value }))
                    }
                  />
                </Field>
              ))}
              <Field
                label="Country code"
                htmlFor="company-profile-country"
                hint="ISO alpha-2 code (e.g. GB)"
              >
                <Input
                  id="company-profile-country"
                  aria-label="Country code"
                  autoComplete="off"
                  maxLength={2}
                  value={valueFor("country_code")}
                  onChange={(event) =>
                    setOverrides((current) => ({
                      ...current,
                      country_code: event.target.value,
                    }))
                  }
                />
              </Field>
            </div>

            <div className="form-actions">
              <Button variant="primary" disabled={save.isPending} onClick={onSave}>
                {save.isPending ? "Saving…" : "Save"}
              </Button>
            </div>

            <div style={{ marginTop: "12px" }}>
              <p className="cell-sub">Company logo</p>
              {profile?.has_logo ? (
                <img
                  src={companyLogoUrl(profile.logo?.sha256 ?? null)}
                  alt="Company logo"
                  data-testid="company-logo-preview"
                  style={{ maxWidth: "220px", maxHeight: "80px", display: "block", margin: "8px 0" }}
                />
              ) : (
                <p className="cell-sub">No logo uploaded.</p>
              )}
              {logoError ? (
                <div className="error-state" role="alert">
                  {logoError}
                </div>
              ) : null}
              <label htmlFor="company-profile-logo-file">Logo file (PNG or JPEG)</label>
              <input
                id="company-profile-logo-file"
                aria-label="Company logo file"
                type="file"
                accept=".png,.jpg,.jpeg,image/png,image/jpeg"
                disabled={uploadLogo.isPending}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) {
                    setLogoError(null);
                    uploadLogo.mutate(file);
                  }
                  event.target.value = "";
                }}
              />
              <p className="cell-sub">
                {uploadLogo.isPending ? "Uploading…" : "A new file replaces the current logo."}
              </p>
            </div>
          </>
        )}
      </PanelBody>
    </Panel>
  );
}
