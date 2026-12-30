import { Accordion, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import type { Schemas } from "../../api";
import { IssueText, useFormat, useMessages } from "../../i18n";
import type { Account } from "../accounts/queries";
import { Paged } from "../Paged";
import { KnownRows, UpdatedRows } from "./BatchRows";
import { Figure } from "./Figure";
import type { Batch } from "./queries";

const PAGE_SIZE = 10;

type Issue = Schemas["UploadIssue"];

interface RowReportProps {
  batch: Batch;
  currency: Account["currency"];
}

/** What became of every row of the file: the counts, and the rows that are not simply added. */
export function RowReport({ batch, currency }: RowReportProps) {
  const { rowReport: text } = useMessages();
  const format = useFormat();
  const report = batch.report ?? null;
  if (report === null) {
    return (
      <Stack gap="sm">
        <Title order={3}>{text.title}</Title>
        <Text c="dimmed">{text.unavailable}</Text>
      </Stack>
    );
  }

  const { counters } = report;
  // The failed ones first: they are the ones to act on. Open with them are the
  // updated ones, as the bank may have renamed a payment the User looks for.
  const groups = [
    { key: "failed", label: text.failed, count: counters.failed, issues: report.failed },
    { key: "updated", label: text.updated, count: counters.updated, issues: null },
    { key: "skipped", label: text.skipped, count: counters.skipped, issues: report.skipped },
    { key: "known", label: text.known, count: counters.duplicates, issues: report.duplicates },
  ].filter(({ count }) => count > 0);

  return (
    <Stack gap="sm">
      <Title order={3}>{text.title}</Title>
      <SimpleGrid cols={{ base: 2, xs: 3, sm: 6 }} spacing="sm">
        <Figure label={text.added} value={format.count(counters.saved)} />
        <Figure label={text.updated} value={format.count(counters.updated)} />
        <Figure label={text.known} value={format.count(counters.duplicates)} />
        <Figure label={text.skipped} value={format.count(counters.skipped)} />
        <Figure label={text.otherProduct} value={format.count(counters.foreign_product)} />
        <Figure
          label={text.failed}
          value={format.count(counters.failed)}
          {...(counters.failed > 0 && { color: "red" })}
        />
      </SimpleGrid>
      <Text size="sm" c="dimmed">
        {text.total(format.count(counters.total_rows))}
        {counters.updated > 0 && ` ${text.updatedWhy}`}
        {counters.foreign_product > 0 && ` ${text.otherProductWhy}`}
      </Text>
      {groups.length > 0 && (
        <>
          <Accordion multiple defaultValue={["failed", "updated"]} variant="contained">
            {groups.map(({ key, label, count, issues }) => (
              <Accordion.Item key={key} value={key}>
                <Accordion.Control>
                  {label}: {format.count(count)}
                </Accordion.Control>
                <Accordion.Panel>
                  <Stack gap="sm">
                    {issues === null ? (
                      <UpdatedRows batch={batch} currency={currency} />
                    ) : (
                      <Issues issues={issues} count={count} batch={batch} currency={currency} />
                    )}
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
          {groups.some(({ issues }) => issues !== null && !areKnown(issues)) && (
            <Text size="sm" c="dimmed">
              {text.numbering}
            </Text>
          )}
        </>
      )}
    </Stack>
  );
}

/** The rows of one kind that the report lists, out of `count`. */
function Issues({ issues, count, ...props }: RowReportProps & { issues: Issue[]; count: number }) {
  const { rowReport: text } = useMessages();
  const format = useFormat();
  return (
    <>
      {issues.length < count && <Text size="sm">{text.cut(format.count(issues.length))}</Text>}
      {areKnown(issues) ? (
        <KnownRows {...props} />
      ) : (
        // Not in the Account, or, in an older report, not said which it is.
        <Paged items={issues} size={PAGE_SIZE}>
          {(visible) => visible.map((issue) => <IssueItem key={issue.row_number} issue={issue} />)}
        </Paged>
      )}
    </>
  );
}

/** Whether the report says which Transactions of the Account these rows are. */
function areKnown(issues: Issue[]): boolean {
  return issues.some((issue) => issue.transaction_id);
}

/** Where the row is in the file, why it was left out, and the row itself to recognise it by. */
function IssueItem({ issue }: { issue: Issue }) {
  const { rowReport: text } = useMessages();
  const values = Object.values(issue.row ?? {}).filter(Boolean);
  return (
    <div>
      <Text size="sm">
        <Text span inherit fw={600}>
          {text.place(issue.row_number ?? 0, issue.line_number ?? 0)}
        </Text>{" "}
        <IssueText of={issue} />
      </Text>
      {values.length > 0 && (
        <Text size="xs" c="dimmed" lineClamp={3}>
          {values.join(" · ")}
        </Text>
      )}
    </div>
  );
}
