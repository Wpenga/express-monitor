import { HStack, VStack } from '@astryxdesign/core/Stack';
import { Heading } from '@astryxdesign/core/Heading';
import { Text } from '@astryxdesign/core/Text';

/** 各页面统一页头：左标题 + 一行副标题，右操作区 */
export default function PageHeader({ title, subtitle, actions }) {
  return (
    <HStack hAlign="between" vAlign="center" gap={4} wrap="wrap">
      <VStack gap={1}>
        <Heading level={1}>{title}</Heading>
        {subtitle ? (
          <Text type="supporting" color="secondary">
            {subtitle}
          </Text>
        ) : null}
      </VStack>
      {actions ? (
        <HStack gap={2} vAlign="center" wrap="wrap">
          {actions}
        </HStack>
      ) : null}
    </HStack>
  );
}
