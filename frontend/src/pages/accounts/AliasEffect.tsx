import { Alert, Button, Checkbox, List, Loader, Spoiler, Stack, Table, Text } from "@mantine/core";
import type { UseQueryResult } from "@tanstack/react-query";
import { ErrorText, useFormat, useMessages } from "../../i18n";
import { whole } from "../tables";
import type { AliasPreview } from "./queries";

type Names = AliasPreview["to_internal"];
type Conflicts = AliasPreview["categorised"];

/** About six names; the rest unfold. */
const NAMES_HEIGHT = 150;
/** About five transfers, half of the sixth saying there are more. */
const TRANSFERS_HEIGHT = 290;

const total = (names: Names) => names.reduce((sum, each) => sum + each.transfers, 0);

export type AgreementNeeded = "agreeMissing" | "agreeOutdated";

interface AliasEffectProps {
  preview: UseQueryResult<AliasPreview>;
  /** Whether the User agrees to clear the Categories listed here. */
  agreed: boolean;
  onAgree: (agreed: boolean) => void;
  /** Why the last try to save needs the agreement given, or given again. */
  agreementNeeded: AgreementNeeded | null;
}

/** What saving the Aliases will do to the transfers already saved, before the User saves them. */
export function AliasEffect({ preview, agreed, onAgree, agreementNeeded }: AliasEffectProps) {
  const { aliasEffect: text, tryAgain } = useMessages();
  const format = useFormat();

  if (preview.data === undefined) {
    return preview.error ? (
      <Alert color="yellow" title={text.failed}>
        <Stack gap="xs" align="flex-start">
          <Text size="sm">
            <ErrorText of={preview.error} />
          </Text>
          <Text size="sm">{text.failedWhy}</Text>
          <Button
            size="xs"
            variant="default"
            loading={preview.isFetching}
            onClick={() => preview.refetch()}
          >
            {tryAgain}
          </Button>
        </Stack>
      </Alert>
    ) : (
      <Loader size="sm" aria-label={text.checking} />
    );
  }

  const { to_internal, to_external, categorised, in_reimbursement } = preview.data;
  if (to_internal.length === 0 && to_external.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        {text.nothing}
      </Text>
    );
  }
  // No agreement gets past a Reimbursement, so none is asked for then.
  const blocked = in_reimbursement.total > 0;
  const clearing = categorised.total > 0;
  return (
    <Alert
      color={blocked ? "red" : clearing ? "orange" : "blue"}
      title={blocked ? text.blocked : clearing ? text.clearing : text.title}
    >
      <Stack gap="xs">
        {to_internal.length > 0 && (
          <NameList title={text.toInternal(format.count(total(to_internal)))} names={to_internal} />
        )}
        {to_external.length > 0 && (
          <NameList title={text.toExternal(format.count(total(to_external)))} names={to_external} />
        )}
        {blocked && (
          <ConflictList
            title={text.inReimbursement(format.count(in_reimbursement.total))}
            conflicts={in_reimbursement}
          />
        )}
        {clearing && (
          <ConflictList
            title={text.categorised(format.count(categorised.total))}
            conflicts={categorised}
          />
        )}
        {clearing && !blocked && (
          <Checkbox
            label={text.agree}
            description={text.agreeFinal}
            checked={agreed}
            onChange={(event) => onAgree(event.currentTarget.checked)}
            error={agreementNeeded && !agreed && text[agreementNeeded]}
          />
        )}
      </Stack>
    </Alert>
  );
}

function NameList({ title, names }: { title: string; names: Names }) {
  const { aliasEffect: text } = useMessages();
  const format = useFormat();
  return (
    <div>
      <Text size="sm">{title}</Text>
      <Spoiler maxHeight={NAMES_HEIGHT} showLabel={text.showAll} hideLabel={text.showFewer}>
        <List size="sm" style={{ overflowWrap: "anywhere" }}>
          {names.map(({ name, transfers }) => (
            <List.Item key={name}>{text.name(name, format.count(transfers))}</List.Item>
          ))}
        </List>
      </Spoiler>
    </div>
  );
}

/** The transfers in the way. The date and Category sit under the name: the drawer is narrow. */
function ConflictList({ title, conflicts }: { title: string; conflicts: Conflicts }) {
  const { aliasEffect: text } = useMessages();
  const format = useFormat();
  const { total, transfers } = conflicts;
  return (
    <div>
      <Text size="sm" fw={600}>
        {title}
      </Text>
      <Spoiler maxHeight={TRANSFERS_HEIGHT} showLabel={text.showAll} hideLabel={text.showFewer}>
        <Table horizontalSpacing={0}>
          <Table.Thead style={whole}>
            <Table.Tr>
              <Table.Th>{text.transfer}</Table.Th>
              <Table.Th ta="right">{text.amount}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {transfers.map((each) => (
              <Table.Tr key={each.id}>
                <Table.Td style={{ overflowWrap: "anywhere" }}>
                  <Text size="sm">{each.merchant}</Text>
                  <Text size="xs" c="dimmed">
                    {[format.day(each.completed_date), each.category_name]
                      .filter(Boolean)
                      .join(" · ")}
                  </Text>
                </Table.Td>
                <Table.Td ta="right" style={{ ...whole, verticalAlign: "top" }}>
                  {format.money(each.amount, each.currency)}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Spoiler>
      {total > transfers.length && (
        <Text size="sm">{text.listedOf(format.count(transfers.length), format.count(total))}</Text>
      )}
    </div>
  );
}
