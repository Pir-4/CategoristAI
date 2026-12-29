import { Accordion, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import type { Schemas } from "../../api";
import { IssueText, useFormat, useMessages } from "../../i18n";
import { Paged } from "../Paged";
import { Figure } from "./Figure";

const PAGE_SIZE = 10;

type Report = Schemas["UploadReport"];
type Issue = Schemas["UploadIssue"];

/** What became of every row of the file: the counts, and the rows that are not in the Batch. */
export function RowReport({ report }: { report: Report | null }) {
  const { rowReport: text } = useMessages();
  const format = useFormat();
  if (report === null) {
    return (
      <Stack gap="sm">
        <Title order={3}>{text.title}</Title>
        <Text c="dimmed">{text.unavailable}</Text>
      </Stack>
    );
  }

  const { counters } = report;
  // The failed ones first and open: they are the ones to act on.
  const groups = [
    { key: "failed", label: text.failed, count: counters.failed, issues: report.failed },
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
          <Accordion multiple defaultValue={["failed"]} variant="contained">
            {groups.map(({ key, label, count, issues }) => (
              <Accordion.Item key={key} value={key}>
                <Accordion.Control>
                  {label}: {format.count(count)}
                </Accordion.Control>
                <Accordion.Panel>
                  <Stack gap="sm">
                    {issues.length < count && (
                      <Text size="sm">{text.cut(format.count(issues.length))}</Text>
                    )}
                    <Paged items={issues} size={PAGE_SIZE}>
                      {(visible) =>
                        visible.map((issue) => <IssueItem key={issue.row_number} issue={issue} />)
                      }
                    </Paged>
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
          <Text size="sm" c="dimmed">
            {text.numbering}
          </Text>
        </>
      )}
    </Stack>
  );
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
