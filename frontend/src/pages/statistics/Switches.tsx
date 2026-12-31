import { Badge, Button, Checkbox, Drawer, Group, Loader, Stack, Text } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { type ReactNode, useRef } from "react";
import { useMessages } from "../../i18n";
import { useAccounts } from "../accounts/queries";
import { underGroups, useCategories, useCategoryGroups } from "../categories/queries";
import { ListsFailed } from "../LoadFailed";
import type { Hidden } from "./view";

interface SwitchesProps {
  /** The one shown: Accounts in another are in no figure anyway. */
  currency: string;
  hidden: Hidden;
  /** Switches these on or off. */
  onShow: (what: keyof Hidden, ids: string[], shown: boolean) => void;
  onShowEverything: () => void;
}

/**
 * What the page counts: a switch for each Category, Category Group and Account
 * in a panel, and a word on the page itself while any of them is off.
 *
 * The archived and the closed have one too, as they count in the past.
 */
export function Switches({ currency, hidden, onShow, onShowEverything }: SwitchesProps) {
  const messages = useMessages();
  const { statistics: text } = messages;
  const [opened, panel] = useDisclosure(false);
  const button = useRef<HTMLButtonElement>(null);
  const accounts = useAccounts();
  const categories = useCategories();
  const groups = useCategoryGroups();

  const inCurrency = accounts.data?.filter((account) => account.currency === currency);
  // An id in the address may be of something that is gone, which hides nothing.
  // When a list could not be read nobody knows: better to say it than to let a
  // part pass for the whole.
  const isPartial =
    (hidden.hidden_category_id.length > 0 &&
      (categories.data?.some(({ id }) => hidden.hidden_category_id.includes(id)) ??
        categories.isError)) ||
    (hidden.hidden_account_id.length > 0 &&
      (inCurrency?.some(({ id }) => hidden.hidden_account_id.includes(id)) ?? accounts.isError));

  const lists = categories.data &&
    groups.data &&
    inCurrency && {
      sections: underGroups(categories.data, groups.data).filter(
        (section) => section.categories.length > 0,
      ),
      accounts: inCurrency,
    };
  // A User without groups sees a plain list.
  const grouped = lists?.sections.some((section) => section.group !== null);

  return (
    <>
      <Group>
        <Button ref={button} variant="default" onClick={panel.open}>
          {text.whatToShow}
        </Button>
        {isPartial && (
          <Group gap="xs">
            <Text fw={500}>{text.partial}</Text>
            <Button
              variant="subtle"
              onClick={() => {
                onShowEverything();
                // This button goes away with the notice.
                button.current?.focus();
              }}
            >
              {text.showEverything}
            </Button>
          </Group>
        )}
      </Group>

      <Drawer
        opened={opened}
        onClose={panel.close}
        position="right"
        title={text.whatToShow}
        // Light enough to see the figures follow beside the panel.
        overlayProps={{ backgroundOpacity: 0.15 }}
      >
        <Stack style={{ overflowWrap: "anywhere" }}>
          <ListsFailed title={text.switchesFailed} queries={[accounts, categories, groups]} />
          {[accounts, categories, groups].some((query) => query.isPending) && <Loader />}
          {lists && (
            <>
              <Text c="dimmed" size="sm">
                {text.whatToShowHint}
              </Text>
              <Section name={messages.shell.categories}>
                {lists.sections.map(({ group, categories: inside }) => {
                  const switches = inside.map((category) => (
                    <Switch
                      key={category.id}
                      name={category.name}
                      {...(!category.is_active && { mark: messages.categories.archived })}
                      ids={[category.id]}
                      hidden={hidden.hidden_category_id}
                      onShow={(ids, shown) => onShow("hidden_category_id", ids, shown)}
                    />
                  ));
                  if (!grouped) {
                    return switches;
                  }
                  const name = group?.name ?? messages.categories.noGroup;
                  return (
                    <Stack key={group?.id ?? "none"} gap="xs" role="group" aria-label={name}>
                      <Switch
                        name={name}
                        heading
                        ids={inside.map((category) => category.id)}
                        hidden={hidden.hidden_category_id}
                        onShow={(ids, shown) => onShow("hidden_category_id", ids, shown)}
                      />
                      <Stack gap="xs" pl="xl">
                        {switches}
                      </Stack>
                    </Stack>
                  );
                })}
              </Section>
              <Section name={messages.shell.accounts}>
                {lists.accounts.map((account) => (
                  <Switch
                    key={account.id}
                    name={account.name}
                    {...(!account.is_active && { mark: messages.accounts.closed })}
                    ids={[account.id]}
                    hidden={hidden.hidden_account_id}
                    onShow={(ids, shown) => onShow("hidden_account_id", ids, shown)}
                  />
                ))}
              </Section>
            </>
          )}
        </Stack>
      </Drawer>
    </>
  );
}

function Section({ name, children }: { name: string; children: ReactNode }) {
  return (
    <Stack gap="xs" role="group" aria-label={name}>
      <Text fw={600}>{name}</Text>
      {children}
    </Stack>
  );
}

interface SwitchProps {
  name: string;
  /** That it is archived or closed. */
  mark?: string;
  heading?: boolean;
  /** What it switches: itself, or all that a group has. */
  ids: string[];
  hidden: string[];
  onShow: (ids: string[], shown: boolean) => void;
}

/**
 * A checkbox and not Mantine's `Switch`: only a checkbox can say that some of
 * a group are on. One that says so turns the rest on.
 */
function Switch({ name, mark, heading = false, ids, hidden, onShow }: SwitchProps) {
  const off = ids.filter((id) => hidden.includes(id)).length;
  return (
    <Checkbox
      label={
        <Group gap="xs">
          <Text inherit {...(heading && { fw: 600 })}>
            {name}
          </Text>
          {mark && (
            <Badge color="gray" variant="light" size="sm" miw="max-content">
              {mark}
            </Badge>
          )}
        </Group>
      }
      checked={off === 0}
      indeterminate={off > 0 && off < ids.length}
      onChange={() => onShow(ids, off > 0)}
    />
  );
}
